import "./MemoryPanel.scss";
import "@/components/settings/settingsView/SettingsView.scss";
import { useCallback, useEffect, useState } from "react";
import { ArrowClockwise } from "@phosphor-icons/react";
import { fetchProposals, fetchStagingNotes } from "@/services/MemoryService";
import type {
  MemoryFileInfo,
  MemoryScope,
} from "@/globals/ts/types/DataInterfaces";
import { groupMemoryFiles } from "@/services/MemoryGroupingService";
import HistoryView from "@/components/memory/historyView/HistoryView";
import ProposalsView from "@/components/memory/proposalsView/ProposalsView";
import QueueView from "@/components/memory/queueView/QueueView";
import SpecsView from "@/components/memory/specsView/SpecsView";
import TodoView from "@/components/todo/todoView/TodoView";
import { useTranslation } from "react-i18next";
import { isPageActive, subscribePageActive } from "@/hooks/usePageActive";
import Badge from "@/components/ui/badge/Badge";
import Select from "@/components/ui/select/Select";
import Modal from "@/components/ui/modal/Modal";
import ModalHeader from "@/components/ui/modalHeader/ModalHeader";
import IconButton from "@/components/ui/iconButton/IconButton";
import StatusText from "@/components/ui/statusText/StatusText";
import SectionLabel from "@/components/ui/sectionLabel/SectionLabel";
import ListRow from "@/components/ui/listRow/ListRow";
import RowHint from "@/components/ui/rowHint/RowHint";
import { QUEUE_COUNT_LIMIT } from "@/hooks/useMemoryIndex";

export type MemoryView = "files" | "todo" | "specs" | "history" | "queue";

const VIEWS: ReadonlyArray<{ id: MemoryView; label: string }> = [
  { id: "files", label: "common:general.files" },
  { id: "todo", label: "common:general.todo" },
  { id: "specs", label: "common:general.spec" },
  { id: "history", label: "memory:memoryPanel.history" },
  { id: "queue", label: "memory:memoryPanel.queue" },
];
export const VIEW_STORAGE_KEY = "chassis.memory.view";
export const SCOPE_STORAGE_KEY = "chassis.memory.scope";
type ScopeFilter = MemoryScope | "all";
const SCOPES: ReadonlyArray<{ id: ScopeFilter; label: string }> = [
  { id: "all", label: "common:general.all" },
  { id: "project", label: "common:general.project" },
  { id: "user", label: "memory:memoryPanel.user" },
];
const REFRESH_MS = 30_000;

function loadView(): MemoryView {
  try {
    const saved = window.localStorage.getItem(VIEW_STORAGE_KEY);
    return saved === "todo" ||
      saved === "specs" ||
      saved === "history" ||
      saved === "queue"
      ? saved
      : "files";
  } catch {
    return "files";
  }
}

function loadScope(): ScopeFilter {
  try {
    const saved = window.localStorage.getItem(SCOPE_STORAGE_KEY);
    return saved === "project" || saved === "user" ? saved : "all";
  } catch {
    return "all";
  }
}

/** Scope as a compact select on the right of the toolbar row. */
function ScopePill({
  scope,
  onChange,
}: {
  scope: ScopeFilter;
  onChange: (scope: ScopeFilter) => void;
}) {
  const { t } = useTranslation("common");
  return (
    <Select
      className="mem-scope"
      label={t("memory:memoryPanel.memoryScope")}
      value={scope}
      options={SCOPES.map((item) => ({ value: item.id, label: t(item.label) }))}
      onChange={(value) => onChange(value as ScopeFilter)}
    />
  );
}

interface MemoryPanelProps {
  /** The section it opens on; without one, the last one used. */
  initialView?: MemoryView;
  files: MemoryFileInfo[];
  error: string | null;
  selectedPath: string | null;
  /** A note picked in the list: the caller closes this modal and shows it in the side panel. */
  onOpenMemory: (path: string) => void;
  /** Reload the memory index (after an undo). */
  onRefresh?: () => void;
  /** "Add a remote" in History: the caller closes this modal and opens the memory settings. */
  onAddRemote?: () => void;
  onClose: () => void;
}

/**
 * The memory modal: the frame of Settings (title bar with close, the list of sections on the left),
 * with Files, Todo, Spec, History and Queue as its sections.
 */
export default function MemoryPanel({
  initialView,
  files,
  error,
  selectedPath,
  onOpenMemory,
  onRefresh,
  onAddRemote,
  onClose,
}: MemoryPanelProps) {
  const { t } = useTranslation("common");
  const [view, setView] = useState<MemoryView>(initialView ?? loadView);
  /** Phone: false shows the list of sections, true the open section full screen. */
  const [detail, setDetail] = useState(false);
  const [tick, setTick] = useState(0);
  const [pending, setPending] = useState(0);
  const [noteIds, setNoteIds] = useState<number[] | null>(null);
  const [proposals, setProposals] = useState(0);
  const [scope, setScope] = useState<ScopeFilter>(loadScope);
  const visible = files.filter(
    (file) => scope === "all" || (file.scope ?? "project") === scope
  );
  const sections = groupMemoryFiles(visible);
  const queueCount = pending + proposals;

  const selectView = useCallback((next: MemoryView) => {
    setView(next);
    if (next !== "queue") setNoteIds(null);
    try {
      window.localStorage.setItem(VIEW_STORAGE_KEY, next);
    } catch {
      // storage unavailable: the choice just is not remembered
    }
  }, []);

  const selectScope = useCallback((next: ScopeFilter) => {
    setScope(next);
    try {
      window.localStorage.setItem(SCOPE_STORAGE_KEY, next);
    } catch {
      // storage unavailable: the choice just is not remembered
    }
  }, []);

  const showNotes = (ids: number[]) => {
    setNoteIds(ids);
    selectView("queue");
  };

  // Pending badge: reload with every refresh tick.
  useEffect(() => {
    let active = true;
    fetchProposals().then(
      (list) => active && setProposals(Array.isArray(list) ? list.length : 0),
      () => active && setProposals(0)
    );
    fetchStagingNotes({ status: "pending", limit: QUEUE_COUNT_LIMIT }).then(
      (list) => active && setPending(Array.isArray(list) ? list.length : 0),
      () => active && setPending(0)
    );
    return () => {
      active = false;
    };
  }, [tick]);

  // Auto refresh while History/Queue is visible; also on focus.
  useEffect(() => {
    if (view === "files" || view === "todo") return;
    const bump = () => {
      if (isPageActive()) setTick((value) => value + 1);
    };
    const timer = window.setInterval(bump, REFRESH_MS);
    const unsubscribe = subscribePageActive(bump);
    window.addEventListener("focus", bump);
    return () => {
      window.clearInterval(timer);
      unsubscribe();
      window.removeEventListener("focus", bump);
    };
  }, [view]);

  const refreshed = () => {
    onRefresh?.();
    setTick((value) => value + 1);
  };

  return (
    <Modal
      variant="action"
      className="settings-modal"
      onClose={onClose}
      data-view={detail ? "detail" : "list"}
      aria-label={t("general.memory")}
    >
      <nav
        className="settings-nav"
        aria-label={t("memory:memoryPanel.memorySections")}
      >
        <ModalHeader title={t("general.memory")} onClose={onClose} />
        {VIEWS.map((item) => (
          <button
            key={item.id}
            type="button"
            className="settings-nav__item mem-nav__item"
            aria-current={view === item.id ? "page" : undefined}
            onClick={() => {
              selectView(item.id);
              setDetail(true);
            }}
          >
            {t(item.label)}
            {item.id === "queue" && queueCount > 0 && (
              <Badge
                variant="count"
                aria-label={t("general.pending", { n: queueCount })}
              >
                {queueCount >= QUEUE_COUNT_LIMIT
                  ? `${QUEUE_COUNT_LIMIT}+`
                  : queueCount}
              </Badge>
            )}
          </button>
        ))}
      </nav>
      <div className="settings-main">
        <ModalHeader
          title={t(VIEWS.find((item) => item.id === view)?.label ?? "")}
          onBack={() => setDetail(false)}
          onClose={onClose}
        />
        <div className="modal__body mem-body">
          {(view === "files" || view === "history" || view === "queue") && (
            <div className="mem-head">
              {view === "queue" ? (
                <IconButton
                  className="mem-refresh"
                  aria-label={t("general.refresh")}
                  title={t("general.refresh")}
                  onClick={() => setTick((value) => value + 1)}
                >
                  <ArrowClockwise className="ic" />
                </IconButton>
              ) : (
                <ScopePill scope={scope} onChange={selectScope} />
              )}
            </div>
          )}
          {error && <StatusText variant="panel-error">{error}</StatusText>}
          {view === "todo" && <TodoView />}
          {view === "specs" && <SpecsView tick={tick} />}
          {view === "history" && (
            <HistoryView
              scope={scope}
              tick={tick}
              onOpenMemory={onOpenMemory}
              onShowNotes={showNotes}
              onAddRemote={onAddRemote}
              onUndone={refreshed}
            />
          )}
          {view === "queue" && (
            <>
              <ProposalsView tick={tick} onChanged={refreshed} />
              <QueueView
                tick={tick}
                noteIds={noteIds}
                onClearIds={() => setNoteIds(null)}
                pending={pending}
                onReviewed={refreshed}
              />
            </>
          )}
          {view === "files" && (
            <>
              {sections.map((section) => (
                <div key={section.id}>
                  <SectionLabel inList>
                    <span>{section.label}</span>
                    <span className="section-label__hint">
                      {section.files.length}
                    </span>
                  </SectionLabel>
                  {section.files.map((file) => (
                    <ListRow
                      as="button"
                      key={file.path}
                      className="mrow"
                      selected={file.path === selectedPath}
                      onClick={() => onOpenMemory(file.path)}
                    >
                      <span className="l1">
                        <span className="t">
                          {file.scope === "user" && (
                            <Badge variant="accent">
                              {t("memory:shared.user")}
                            </Badge>
                          )}
                          {file.name}
                        </span>
                        <RowHint className="mono">{file.updated}</RowHint>
                      </span>
                      {file.description && (
                        <span className="mrow-desc">{file.description}</span>
                      )}
                    </ListRow>
                  ))}
                </div>
              ))}
            </>
          )}
        </div>
      </div>
    </Modal>
  );
}
