import { useCallback, useEffect, useRef, useState } from "react";
import { ArrowCounterClockwise, MagnifyingGlass } from "@phosphor-icons/react";
import {
  fetchMemoryHistory,
  fetchUserHistory,
  notifyUndone,
  undoErrorCode,
  undoMemoryCommit,
  undoUserCommit,
} from "@/services/MemoryService";
import type {
  MemoryCommit,
  MemoryScope,
} from "@/globals/ts/types/DataInterfaces";
import ConfirmDialog from "@/components/ui/confirmDialog/ConfirmDialog";
import { clockTime, dayLabel, groupByDay } from "@/utils/DayGroupUtils";
import { memoryFilePath } from "@/utils/MemoryPathUtils";
import { loadNotesSeen, markNotesSeen } from "@/utils/NotesSeenUtils";
import { UNDO_MESSAGES } from "@/utils/enums/UndoMessages";
import { useTranslation } from "react-i18next";
import type { TFunction } from "i18next";
import i18n from "@/libs/lang/i18n";
import Button from "@/components/ui/button/Button";
import StatusText from "@/components/ui/statusText/StatusText";
import RowHint from "@/components/ui/rowHint/RowHint";
import IconButton from "@/components/ui/iconButton/IconButton";
import SectionLabel from "@/components/ui/sectionLabel/SectionLabel";
import ExternalEdits from "@/components/memory/externalEdits/ExternalEdits";
import FileLinks from "@/components/memory/fileLinks/FileLinks";
import SyncBar from "@/components/memory/syncBar/SyncBar";

interface HistoryViewProps {
  /** Bumped by the panel to request a reload. */
  tick: number;
  /** Which store's commits to show; ``all`` merges both. */
  scope?: MemoryScope | "all";
  onOpenMemory: (path: string) => void;
  /** The "Show" link of a commit with new notes opens those notes in the Queue. */
  onShowNotes: (ids: number[]) => void;
  /** The "add a remote" link of the last line. */
  onAddRemote?: () => void;
  /** Called after a successful undo, so the memory index can reload. */
  onUndone: () => void;
}

/** The API caps history at 500; the view pages and searches that window client-side. */
const FULL_HISTORY = 500;
const PAGE_SIZE = 20;
/** Only notes saved in the last day are announced as new, as the old notice did. */
const NEW_WINDOW_MS = 24 * 3_600_000;

function displaySubject(subject: string): string {
  return subject.replace(/^memory(\[user\])?: /, "");
}

/** The short label of who made a commit, from its `Chassis-*` trailers. */
function sourceLabel(
  commit: MemoryCommit,
  t: TFunction<"memory">
): string | null {
  const source = commit.source;
  if (!source) return null;
  if (source === "session" && commit.kind === "extraction") {
    return t("historyView.sourceExtraction");
  }
  if (source === "session" && commit.kind === "note") {
    return t("historyView.sourceNote");
  }
  if (source === "session") {
    const kind =
      commit.kind === "reasoning" || commit.kind === "orchestrator"
        ? t("sessions:sessions.reasoning")
        : commit.kind === "worker"
          ? t("common:general.worker")
          : (commit.kind ?? "");
    return t("historyView.sourceSession", {
      kind,
      provider: commit.provider ?? "",
    });
  }
  if (source === "ui") return t("historyView.sourceUi");
  if (source === "external/files") return t("historyView.sourceFiles");
  return t("historyView.sourceExternal", {
    harness: source.replace(/^external\//, ""),
  });
}

function undoLabel(subject: string): string | null {
  const match = /^Revert "(.*)"$/.exec(subject);
  return match ? displaySubject(match[1]) : null;
}

export default function HistoryView({
  tick,
  scope = "project",
  onOpenMemory,
  onShowNotes,
  onAddRemote,
  onUndone,
}: HistoryViewProps) {
  const { t } = useTranslation("memory");
  const [commits, setCommits] = useState<MemoryCommit[]>([]);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [pending, setPending] = useState<MemoryCommit | null>(null);
  const [busy, setBusy] = useState(false);
  const [undoError, setUndoError] = useState<string | null>(null);
  const loadId = useRef(0);
  const [query, setQuery] = useState("");
  const [page, setPage] = useState(0);
  /** The stamp as it was when the view opened: the dots stay while it is open. */
  const [seenAtOpen] = useState(loadNotesSeen);
  const [openedAt] = useState(Date.now);
  const [opened, setOpened] = useState<string[]>([]);

  const load = useCallback(() => {
    const id = ++loadId.current;
    const size = FULL_HISTORY;
    const tag = (list: MemoryCommit[], tagged: MemoryScope) =>
      (Array.isArray(list) ? list : []).map((commit) => ({
        ...commit,
        scope: tagged,
      }));
    const parts: Promise<MemoryCommit[]>[] = [];
    if (scope !== "user") {
      parts.push(fetchMemoryHistory(size).then((list) => tag(list, "project")));
    }
    if (scope !== "project") {
      // The user's repo may not exist yet: that is an empty history, not an error.
      parts.push(
        fetchUserHistory(size).then(
          (list) => tag(list, "user"),
          () => []
        )
      );
    }
    Promise.all(parts).then(
      (lists) => {
        if (id === loadId.current) {
          const merged = lists
            .flat()
            .sort((a, b) => b.date.localeCompare(a.date));
          setCommits(merged);
          setLoadError(null);
        }
      },
      (cause) => {
        if (id === loadId.current) {
          setLoadError(
            cause instanceof Error
              ? cause.message
              : i18n.t("memory:historyView.failedToLoad")
          );
        }
      }
    );
  }, [scope]);

  useEffect(() => {
    load();
  }, [load, tick]);

  // Opening History marks the notes it lists as seen.
  useEffect(() => {
    markNotesSeen(
      Math.max(0, ...commits.flatMap((commit) => commit.notes ?? []))
    );
  }, [commits]);

  const isNew = (commit: MemoryCommit) =>
    !opened.includes(commit.sha) &&
    Math.max(0, ...(commit.notes ?? [])) > seenAtOpen &&
    openedAt - Date.parse(commit.date) < NEW_WINDOW_MS;

  async function confirmUndo() {
    if (!pending || busy) return;
    setBusy(true);
    try {
      await (pending.scope === "user" ? undoUserCommit : undoMemoryCommit)(
        pending.sha
      );
      setPending(null);
      setUndoError(null);
      load();
      onUndone();
      notifyUndone();
    } catch (cause) {
      const code = undoErrorCode(cause);
      setUndoError(
        code
          ? t(UNDO_MESSAGES[code])
          : cause instanceof Error
            ? cause.message
            : t("historyView.undoFailed")
      );
      setPending(null);
      load();
    } finally {
      setBusy(false);
    }
  }

  const needle = query.trim().toLowerCase();
  const matching = needle
    ? commits.filter((commit) =>
        [commit.subject, commit.sha, ...commit.files].some((text) =>
          text.toLowerCase().includes(needle)
        )
      )
    : commits;
  const pageCount = Math.max(1, Math.ceil(matching.length / PAGE_SIZE));
  const current = Math.min(page, pageCount - 1);
  const shown = matching.slice(current * PAGE_SIZE, (current + 1) * PAGE_SIZE);

  const days = groupByDay(shown, (commit) => commit.date);

  return (
    <div className="mem-view">
      <ExternalEdits
        tick={tick}
        scope={scope}
        onUndone={onUndone}
        onOpenMemory={onOpenMemory}
      />
      <label className="mem-search">
        <MagnifyingGlass className="ic" aria-hidden="true" />
        <input
          type="search"
          value={query}
          placeholder={t("historyView.searchHistory")}
          aria-label={t("historyView.searchHistory")}
          onChange={(event) => {
            setQuery(event.target.value);
            setPage(0);
          }}
        />
      </label>
      {loadError && <StatusText variant="panel-error">{loadError}</StatusText>}
      {undoError && (
        <StatusText variant="panel-error" role="alert">
          {undoError}
        </StatusText>
      )}
      {shown.length === 0 && !loadError && (
        <p className="mem-empty">
          {needle
            ? t("historyView.noMatchingCommits")
            : t("historyView.noMemoryChangesYet")}
        </p>
      )}
      {days.map((group) => (
        <section key={group.day} aria-label={dayLabel(group.day)}>
          <SectionLabel inList>{dayLabel(group.day)}</SectionLabel>
          <ul
            className="mem-list"
            aria-label={t("historyView.memoryCommits", {
              day: dayLabel(group.day),
            })}
          >
            {group.items.map((commit) => {
              const reverted = Boolean(commit.reverted_by);
              const revertOf = undoLabel(commit.subject);
              const notes = commit.notes ?? [];
              const fresh = isNew(commit);
              const source = sourceLabel(commit, t);
              const undoText = t("historyView.undoThis");
              return (
                <li
                  key={commit.sha}
                  className={`mem-commit${reverted ? " dim" : ""}`}
                >
                  <span className="mem-commit__time">
                    {clockTime(commit.date)}
                  </span>
                  <div className="mem-commit__main">
                    <span className="mem-commit__line">
                      {fresh && (
                        <span
                          className="mem-dot"
                          role="img"
                          aria-label={t("historyView.newNotes")}
                        />
                      )}
                      <span className="mem-subject">
                        {displaySubject(commit.subject)}
                      </span>
                      <span className="mem-commit__meta">
                        {source && <span>{source}</span>}
                        {scope === "all" && (
                          <span>
                            {commit.scope === "user"
                              ? t("shared.user")
                              : t("common:general.project")}
                          </span>
                        )}
                        {reverted && <span>{t("historyView.undone")}</span>}
                        {revertOf && (
                          <span>
                            {t("historyView.undoOf", { id: revertOf })}
                          </span>
                        )}
                        {notes.length > 0 && (
                          <span>
                            <button
                              type="button"
                              className="mem-link"
                              onClick={() => {
                                setOpened((list) => [...list, commit.sha]);
                                markNotesSeen(Math.max(...notes));
                                onShowNotes(notes);
                              }}
                            >
                              {t("historyView.applies", {
                                count: notes.length,
                              })}
                            </button>
                          </span>
                        )}
                      </span>
                    </span>
                    <FileLinks
                      paths={commit.files.map((file) =>
                        memoryFilePath(commit.scope ?? "project", file)
                      )}
                      onOpen={onOpenMemory}
                    />
                  </div>
                  {commit.undoable || reverted ? (
                    <IconButton
                      aria-label={undoText}
                      title={
                        reverted ? t(UNDO_MESSAGES.already_reverted) : undoText
                      }
                      disabled={!commit.undoable || reverted}
                      onClick={() => {
                        setUndoError(null);
                        setPending(commit);
                      }}
                    >
                      <ArrowCounterClockwise className="ic" />
                    </IconButton>
                  ) : (
                    <span />
                  )}
                </li>
              );
            })}
          </ul>
        </section>
      ))}
      {matching.length > PAGE_SIZE && (
        <div className="mem-pager">
          <Button
            size="sm"
            disabled={current === 0}
            onClick={() => setPage(current - 1)}
          >
            {t("historyView.newer")}
          </Button>
          <RowHint className="mono">
            {current + 1} / {pageCount}
          </RowHint>
          <Button
            size="sm"
            disabled={current >= pageCount - 1}
            onClick={() => setPage(current + 1)}
          >
            {t("historyView.older")}
          </Button>
        </div>
      )}
      <SyncBar tick={tick} onAddRemote={onAddRemote} />
      {pending && (
        <ConfirmDialog
          title={t("historyView.revertThisChange")}
          body={t("historyView.newCommitBody", {
            files: pending.files
              .map((file) => memoryFilePath(pending.scope ?? "project", file))
              .join(", "),
          })}
          confirmLabel={t("historyView.undo")}
          onConfirm={() => void confirmUndo()}
          onCancel={() => setPending(null)}
        />
      )}
    </div>
  );
}
