import { useCallback, useEffect, useRef, useState } from "react";
import {
  applySessionNotes,
  applyStagingNote,
  fetchStagingNotes,
  rejectStagingNote,
} from "@/services/MemoryService";
import { useTodo } from "@/contexts/TodoContext";
import { OpRes } from "@/utils/enums/ActionOps";
import type { MemoryNote, NoteStatus } from "@/globals/ts/types/DataInterfaces";
import { relativeTime } from "@/utils/RelativeTimeUtils";
import { useTranslation } from "react-i18next";
import Badge, { type BadgeVariant } from "@/components/ui/badge/Badge";
import Button from "@/components/ui/button/Button";
import StatusText from "@/components/ui/statusText/StatusText";
import RowHint from "@/components/ui/rowHint/RowHint";

export const PAGE_SIZE = 20;
const MAX_ID_PAGES = 10;

export type QueueFilter = NoteStatus | "all";

const FILTERS: ReadonlyArray<{ id: QueueFilter; label: string }> = [
  { id: "pending", label: "memory:queueView.pending" },
  { id: "flushed", label: "memory:queueView.flushed" },
  { id: "rejected", label: "memory:queueView.rejected" },
  { id: "all", label: "common:general.all" },
];

const STATUS_VARIANT: Record<NoteStatus, BadgeVariant> = {
  pending: "attention",
  flushed: "success",
  rejected: "danger",
};

interface QueueViewProps {
  tick: number;
  /** When set, only these note ids are shown (from a History commit). */
  noteIds: number[] | null;
  onClearIds: () => void;
  /** Pending notes count, shown in the segment badge. */
  pending: number;
  /** A note was applied or rejected: reload the lists and the memory files. */
  onReviewed: () => void;
}

/** A note that can be applied or rejected: pending, or applied and then undone. */
function actionable(note: MemoryNote): boolean {
  return (
    note.status === "pending" ||
    (note.status === "flushed" && note.reason === "undone")
  );
}

interface NoteRowProps {
  note: MemoryNote;
  /** Pending notes of the same session when this is the first of them (more than one). */
  sessionCount: number;
  onChanged: () => void;
}

function NoteRow({ note, sessionCount, onChanged }: NoteRowProps) {
  const { t } = useTranslation("memory");
  const { openRun } = useTodo();
  const [open, setOpen] = useState(false);
  const [mode, setMode] = useState<"edit" | "reject" | null>(null);
  const [text, setText] = useState(note.text);
  const [target, setTarget] = useState(note.target ?? "");
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const undone = note.reason === "undone";
  const canAct = actionable(note);

  async function run(action: () => Promise<OpRes>) {
    setBusy(true);
    if ((await action()) === OpRes.success) {
      setMode(null);
      onChanged();
    }
    setBusy(false);
  }

  return (
    <li className="mem-item">
      <div className="mem-line">
        <Badge mono>{t(`queueView.kind_${note.kind}`)}</Badge>
        <RowHint className="mono">{relativeTime(note.created_at)}</RowHint>
      </div>
      <button
        type="button"
        className={`mem-text${open ? " open" : ""}`}
        aria-expanded={open}
        onClick={() => setOpen((value) => !value)}
      >
        {note.text}
      </button>
      <div className="mem-meta">
        <Badge variant={STATUS_VARIANT[note.status]}>
          {t(`queueView.${note.status}`)}
        </Badge>
        {undone && <Badge variant="danger">{t("queueView.undoneNote")}</Badge>}
        {note.target && <RowHint className="mono">{note.target}</RowHint>}
        {note.session_id ? (
          <button
            type="button"
            className="mem-link"
            title={t("queueView.openSession")}
            onClick={() => openRun(note.session_id as string)}
          >
            {note.source}
          </button>
        ) : (
          <RowHint>{note.source}</RowHint>
        )}
      </div>
      {note.reason && !undone && <p className="mem-reason">{note.reason}</p>}
      {canAct && mode === null && (
        <div className="mem-actions">
          <Button
            size="sm"
            variant="primary"
            disabled={busy}
            onClick={() => void run(() => applyStagingNote(note.id))}
          >
            {t("queueView.apply")}
          </Button>
          <Button size="sm" disabled={busy} onClick={() => setMode("edit")}>
            {t("queueView.editApply")}
          </Button>
          <Button size="sm" disabled={busy} onClick={() => setMode("reject")}>
            {t("queueView.reject")}
          </Button>
          {sessionCount > 1 && note.session_id && (
            <Button
              size="sm"
              variant="ghost"
              disabled={busy}
              onClick={() =>
                void run(() => applySessionNotes(note.session_id as string))
              }
            >
              {t("queueView.applySession", { count: sessionCount })}
            </Button>
          )}
        </div>
      )}
      {canAct && mode === "edit" && (
        <div className="mem-edit">
          <textarea
            className="padd__input"
            aria-label={t("queueView.noteText")}
            rows={3}
            value={text}
            onChange={(event) => setText(event.target.value)}
          />
          <input
            className="padd__input mono"
            aria-label={t("queueView.noteTarget")}
            placeholder={t("queueView.targetPlaceholder")}
            value={target}
            onChange={(event) => setTarget(event.target.value)}
          />
          <div className="mem-actions">
            <Button
              size="sm"
              variant="primary"
              disabled={busy || !text.trim()}
              onClick={() =>
                void run(() => applyStagingNote(note.id, { text, target }))
              }
            >
              {t("queueView.apply")}
            </Button>
            <Button size="sm" disabled={busy} onClick={() => setMode(null)}>
              {t("common:general.cancel")}
            </Button>
          </div>
        </div>
      )}
      {canAct && mode === "reject" && (
        <div className="mem-edit">
          <input
            className="padd__input"
            aria-label={t("queueView.rejectReason")}
            placeholder={t("queueView.reasonPlaceholder")}
            value={reason}
            onChange={(event) => setReason(event.target.value)}
          />
          <div className="mem-actions">
            <Button
              size="sm"
              variant="danger"
              disabled={busy}
              onClick={() =>
                void run(() => rejectStagingNote(note.id, reason.trim()))
              }
            >
              {t("queueView.reject")}
            </Button>
            <Button size="sm" disabled={busy} onClick={() => setMode(null)}>
              {t("common:general.cancel")}
            </Button>
          </div>
        </div>
      )}
    </li>
  );
}

export default function QueueView({
  tick,
  noteIds,
  onClearIds,
  pending,
  onReviewed,
}: QueueViewProps) {
  const { t } = useTranslation("memory");
  const [filter, setFilter] = useState<QueueFilter>("pending");
  const [notes, setNotes] = useState<MemoryNote[]>([]);
  const [hasMore, setHasMore] = useState(false);
  const [loaded, setLoaded] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const loadId = useRef(0);
  const notesRef = useRef(notes);
  useEffect(() => {
    notesRef.current = notes;
  }, [notes]);

  const effectiveFilter: QueueFilter = noteIds ? "all" : filter;
  const idsKey = noteIds ? noteIds.join(",") : "";

  const load = useCallback(
    async (more: boolean) => {
      const id = ++loadId.current;
      const status = effectiveFilter === "all" ? undefined : effectiveFilter;
      try {
        let acc: MemoryNote[] = more ? notesRef.current : [];
        let page: MemoryNote[] = [];
        let pages = 0;
        const wanted = noteIds ? new Set(noteIds) : null;
        // Refresh keeps what the user already paged in, so reload that many rows.
        const limit =
          !more && notesRef.current.length > PAGE_SIZE && !wanted
            ? notesRef.current.length
            : PAGE_SIZE;
        do {
          const before = acc.length > 0 ? acc[acc.length - 1].id : undefined;
          page = await fetchStagingNotes({ status, limit, before_id: before });
          if (!Array.isArray(page)) page = [];
          acc = [...acc, ...page];
          pages += 1;
        } while (
          wanted &&
          page.length === limit &&
          pages < MAX_ID_PAGES &&
          [...wanted].some((wid) => !acc.some((note) => note.id === wid))
        );
        if (id !== loadId.current) return;
        setNotes(acc);
        setHasMore(page.length === limit);
        setError(null);
        setLoaded(true);
      } catch (cause) {
        if (id === loadId.current) {
          setError(
            cause instanceof Error ? cause.message : t("queueView.failedToLoad")
          );
          setLoaded(true);
        }
      }
    },
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [effectiveFilter, idsKey]
  );

  useEffect(() => {
    void load(false);
  }, [load, tick]);

  const shown = noteIds
    ? notes.filter((note) => noteIds.includes(note.id))
    : notes;
  const pendingBySession = new Map<string, number>();
  for (const note of shown) {
    if (note.status === "pending" && note.session_id) {
      pendingBySession.set(
        note.session_id,
        (pendingBySession.get(note.session_id) ?? 0) + 1
      );
    }
  }
  const firstOfSession = new Set<number>();
  const seenSessions = new Set<string>();
  for (const note of shown) {
    if (
      note.status === "pending" &&
      note.session_id &&
      !seenSessions.has(note.session_id)
    ) {
      seenSessions.add(note.session_id);
      firstOfSession.add(note.id);
    }
  }
  const showHint =
    !noteIds && (filter === "pending" || filter === "all") && pending > 0;

  return (
    <div className="mem-view">
      {noteIds ? (
        <div className="mem-filterbar">
          <span>{t("queueView.fromOneChange", { count: noteIds.length })}</span>
          <button type="button" className="mem-link" onClick={onClearIds}>
            {t("queueView.showAll")}
          </button>
        </div>
      ) : (
        <div
          className="mem-filterbar"
          role="group"
          aria-label={t("queueView.filterNotes")}
        >
          {FILTERS.map((item) => (
            <Badge
              key={item.id}
              className="mem-filter"
              pressed={filter === item.id}
              onClick={() => setFilter(item.id)}
            >
              {t(item.label)}
            </Badge>
          ))}
        </div>
      )}
      {showHint && (
        <p className="mem-hint">{t("queueView.pendingNotesWaitHere")}</p>
      )}
      {error && <StatusText variant="panel-error">{error}</StatusText>}
      {loaded && !error && shown.length === 0 && (
        <p className="mem-empty">
          {noteIds
            ? t("queueView.thoseNotesAreNo")
            : filter === "pending" || filter === "all"
              ? t("queueView.noNotesWaiting")
              : t("queueView.noFilterNotes", {
                  filter: t(`queueView.${filter}`).toLowerCase(),
                })}
        </p>
      )}
      <ul className="mem-list" aria-label={t("queueView.memoryNotes")}>
        {shown.map((note) => (
          <NoteRow
            key={note.id}
            note={note}
            sessionCount={
              firstOfSession.has(note.id)
                ? (pendingBySession.get(note.session_id as string) ?? 0)
                : 0
            }
            onChanged={onReviewed}
          />
        ))}
      </ul>
      {hasMore && (
        <Button size="sm" className="mem-more" onClick={() => void load(true)}>
          {t("queueView.loadMore")}
        </Button>
      )}
    </div>
  );
}
