import "./RecapView.scss";
import { useCallback, useEffect, useMemo, useState } from "react";
import {
  ArrowLeft,
  CaretDown,
  CaretRight,
  CheckSquare,
  MagnifyingGlass,
  Trash,
} from "@phosphor-icons/react";
import type { TrashedRun } from "@/globals/ts/types/DataInterfaces";
import type { RunSummary } from "@/globals/ts/types/ResInterfaces";
import {
  deleteSession,
  emptyTrash,
  listTrash,
  purgeTrash,
  restoreTrashed,
} from "@/services/SessionsService";
import ConfirmDialog from "@/components/ui/confirmDialog/ConfirmDialog";
import StatusPill from "@/components/sessions/statusPill/StatusPill";
import {
  displayStatus,
  formatRowCost,
  isRunActive,
  runTitle,
} from "@/services/RunsService";
import {
  RECAP_STATUSES,
  filterRecap,
  recapCounts,
  type RecapStatus,
} from "@/services/RunsRecapService";
import { buildRecap } from "@/services/RunsTiersService";
import { useTranslation } from "react-i18next";
import i18n from "@/libs/lang/i18n";
import Badge from "@/components/ui/badge/Badge";
import Tabs from "@/components/ui/tabs/Tabs";
import EmptyState from "@/components/ui/emptyState/EmptyState";
import Button from "@/components/ui/button/Button";
import IconButton from "@/components/ui/iconButton/IconButton";
import StatusText from "@/components/ui/statusText/StatusText";
import PaneHeader from "@/components/globals/paneHeader/PaneHeader";
import { useRunActions } from "@/hooks/useRunActions";
import Check from "./Check";
import Pager from "./Pager";
import RenameButton from "./RenameButton";
import RowRename from "./RowRename";
import type { Selection } from "./Selection";
import SelectAll from "./SelectAll";
import SubShellRow from "./SubShellRow";
import UnownedSection from "./UnownedSection";
import { usePaged } from "./usePaged";

/** ``deleted 3h ago`` / ``deleted 2d ago`` for a trashed run. */
function trashAge(deletedAt: string): string {
  const minutes = Math.max(
    0,
    Math.round((Date.now() - Date.parse(deletedAt)) / 60_000)
  );
  if (!Number.isFinite(minutes)) {
    return i18n.t("sessions:recapView.deleted");
  }
  if (minutes < 60) {
    return i18n.t("sessions:recapView.deletedMAgo", { n: minutes });
  }
  return minutes < 60 * 24
    ? i18n.t("sessions:recapView.deletedHAgo", { n: Math.round(minutes / 60) })
    : i18n.t("sessions:recapView.deletedDAgo", {
        n: Math.round(minutes / 1440),
      });
}

interface RecapViewProps {
  runs: RunSummary[];
  /** Open an orchestrator in the center with the right panel on its sub-shells. */
  onOpenOrchestrator: (runId: string) => void;
  /** Open a sub-shell's run view in the center. */
  onOpenSubShell: (runId: string) => void;
  onClose: () => void;
  /** Sessions were deleted: drop the selection if it was one of them. */
  onDeleted?: (runIds: string[]) => void;
  /** Re-fetch the run list after a delete or a restore. */
  onRefreshRuns?: () => void | Promise<void>;
}

/** Center view: every session, newest first, each expandable to its sub-shells; and the trash. */
export default function RecapView({
  runs,
  onOpenOrchestrator,
  onOpenSubShell,
  onClose,
  onDeleted,
  onRefreshRuns,
}: RecapViewProps) {
  const { t } = useTranslation("sessions");
  const recap = useMemo(() => buildRecap(runs), [runs]);
  const [tab, setTab] = useState<"sessions" | "trash">("sessions");
  const [expanded, setExpanded] = useState<ReadonlySet<string>>(
    () => new Set()
  );
  const [query, setQuery] = useState("");
  const [status, setStatus] = useState<RecapStatus>("all");
  const [selectMode, setSelectMode] = useState(false);
  const [checked, setChecked] = useState<ReadonlySet<string>>(() => new Set());
  const [confirming, setConfirming] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const actions = useRunActions({ onRefreshRuns });
  const [trash, setTrash] = useState<TrashedRun[] | null>(null);
  const [trashConfirm, setTrashConfirm] = useState<"purge" | "empty" | null>(
    null
  );

  const loadTrash = useCallback(() => {
    listTrash().then(setTrash, (cause) =>
      setError(
        cause instanceof Error && cause.message
          ? cause.message
          : i18n.t("sessions:recapView.couldNotLoadThe")
      )
    );
  }, []);

  useEffect(() => {
    if (tab === "trash") {
      loadTrash();
    }
  }, [tab, loadTrash]);

  async function restoreOne(item: TrashedRun) {
    setError(null);
    try {
      await restoreTrashed(item.run_id);
      void onRefreshRuns?.();
      loadTrash();
    } catch (cause) {
      setError(
        cause instanceof Error && cause.message
          ? cause.message
          : t("recapView.couldNotRestoreThe")
      );
    }
  }

  async function purgeOrEmpty() {
    const action = trashConfirm;
    setTrashConfirm(null);
    setError(null);
    try {
      if (action === "empty") {
        await emptyTrash();
      } else {
        await purgeTrash([...checked]);
      }
    } catch (cause) {
      setError(
        cause instanceof Error && cause.message
          ? cause.message
          : t("recapView.couldNotDeleteFrom")
      );
    }
    leaveSelectMode();
    loadTrash();
  }

  function toggle(runId: string) {
    setExpanded((current) => {
      const next = new Set(current);
      if (!next.delete(runId)) {
        next.add(runId);
      }
      return next;
    });
  }

  function toggleChecked(runId: string) {
    setChecked((current) => {
      const next = new Set(current);
      if (!next.delete(runId)) {
        next.add(runId);
      }
      return next;
    });
  }

  function leaveSelectMode() {
    setSelectMode(false);
    setChecked(new Set());
    setConfirming(false);
  }

  async function deleteChecked() {
    setConfirming(false);
    setError(null);
    const done: string[] = [];
    let failed = 0;
    for (const runId of checked) {
      try {
        await deleteSession(runId);
        done.push(runId);
      } catch {
        failed += 1;
      }
    }
    leaveSelectMode();
    if (done.length > 0) {
      onDeleted?.(done);
    }
    if (failed > 0) {
      setError(t("recapView.couldNotDelete", { count: failed }));
    }
    await onRefreshRuns?.();
  }

  const selection: Selection = {
    active: selectMode,
    checked,
    toggle: toggleChecked,
  };
  const filtered = useMemo(
    () => filterRecap(recap.groups, query, status),
    [recap.groups, query, status]
  );
  const counts = useMemo(
    () => recapCounts(recap.groups, query),
    [recap.groups, query]
  );
  const paged = usePaged(filtered);
  const workers = usePaged(recap.workers);
  const others = usePaged(recap.others);
  const groups = paged.items;
  const selectableIds = useMemo(() => {
    if (tab === "trash") {
      return (trash ?? []).map((item) => item.run_id);
    }
    return [
      ...filtered.flatMap(({ orchestrator, subShells }) => [
        orchestrator,
        ...subShells,
      ]),
      ...recap.workers,
      ...recap.others,
    ]
      .filter((run) => run.pinned !== true && !isRunActive(run))
      .map((run) => run.run_id);
  }, [tab, trash, filtered, recap]);

  return (
    <section
      className="settings-view recap-view"
      aria-label={t("common:general.recap")}
    >
      <PaneHeader>
        <IconButton
          onClick={onClose}
          aria-label={t("common:general.back")}
          title={t("common:general.back")}
        >
          <ArrowLeft className="ic" aria-hidden="true" />
        </IconButton>
        <h1>{t("common:general.recap")}</h1>
        <span className="crumb">
          {t("recapView.sessions", { count: recap.groups.length })}
        </span>
      </PaneHeader>
      <div className="recap-bar">
        <Tabs
          variant="segmented"
          className="recap-tabs"
          label={t("recapView.recapSections")}
          value={tab}
          onChange={(item) => {
            setTab(item);
            leaveSelectMode();
          }}
          items={[
            { id: "sessions", label: t("common:general.sessions") },
            { id: "trash", label: t("recapView.trash") },
          ]}
        />
        <div className="recap-tools">
          {selectMode ? (
            <>
              <SelectAll
                ids={selectableIds}
                checked={checked}
                onChange={setChecked}
              />
              <span className="recap-selected">
                {t("recapView.selectedCount", { count: checked.size })}
              </span>
              {tab === "sessions" ? (
                <Button
                  variant="danger"
                  size="sm"
                  disabled={checked.size === 0}
                  onClick={() => setConfirming(true)}
                >
                  {t("shared.delete")}
                </Button>
              ) : (
                <Button
                  variant="danger"
                  size="sm"
                  disabled={checked.size === 0}
                  onClick={() => setTrashConfirm("purge")}
                >
                  {t("recapView.deleteForever2")}
                </Button>
              )}
              <Button variant="ghost" size="sm" onClick={leaveSelectMode}>
                {t("common:general.cancel")}
              </Button>
            </>
          ) : (
            <>
              <Button
                variant="secondary"
                size="sm"
                disabled={selectableIds.length === 0}
                onClick={() => setSelectMode(true)}
              >
                <CheckSquare className="ic" aria-hidden="true" />
                {t("recapView.select2")}
              </Button>
              {tab === "trash" && trash && trash.length > 0 && (
                <Button
                  variant="danger"
                  size="sm"
                  onClick={() => setTrashConfirm("empty")}
                >
                  <Trash className="ic" aria-hidden="true" />
                  {t("recapView.emptyTrash")}
                </Button>
              )}
            </>
          )}
        </div>
      </div>
      {tab === "sessions" && (
        <div className="recap-filter">
          <label className="recap-search">
            <MagnifyingGlass className="ic" aria-hidden="true" />
            <input
              type="text"
              aria-label={t("recapView.filterSessions")}
              placeholder={t("recapView.filterByTitleRepo")}
              value={query}
              onChange={(event) => {
                setQuery(event.target.value);
                paged.setPage(0);
              }}
            />
          </label>
          <div
            className="recap-chips"
            role="group"
            aria-label={t("recapView.filterByStatus")}
          >
            {RECAP_STATUSES.map((item) => (
              <Badge
                key={item.id}
                pressed={status === item.id}
                onClick={() => {
                  setStatus(item.id);
                  paged.setPage(0);
                }}
              >
                {t(item.label)}
                <span className="mono">{counts[item.id]}</span>
              </Badge>
            ))}
          </div>
        </div>
      )}
      <div className="recap-body">
        {error && <StatusText variant="panel-error">{error}</StatusText>}
        {tab === "trash" && (
          <>
            <p className="trash-note">{t("recapView.deletedStayHere")}</p>
            {trash === null && !error && (
              <EmptyState tone="loading">
                {t("common:general.loading")}
              </EmptyState>
            )}
            {trash?.length === 0 && (
              <EmptyState>{t("recapView.theTrashIsEmpty")}</EmptyState>
            )}
            <ul className="recap-list">
              {trash?.map((item) => (
                <li key={item.run_id} className="recap-orch">
                  <div className="recap-head">
                    {selectMode && (
                      <input
                        type="checkbox"
                        className="row-check"
                        aria-label={t("recapView.select", {
                          title: item.title,
                        })}
                        checked={checked.has(item.run_id)}
                        onChange={() => toggleChecked(item.run_id)}
                      />
                    )}
                    <span
                      className="recap-open trash-title"
                      title={item.run_id}
                    >
                      <span className="recap-title">{item.title}</span>
                      {item.kind === "external" && (
                        <Badge>{t("recapView.claudeCode")}</Badge>
                      )}
                      <span className="recap-count">
                        {trashAge(item.deleted_at)}
                      </span>
                    </span>
                    {!selectMode && (
                      <Button size="tool" onClick={() => void restoreOne(item)}>
                        {t("recapView.restore")}
                      </Button>
                    )}
                  </div>
                </li>
              ))}
            </ul>
          </>
        )}
        {tab === "sessions" && recap.groups.length === 0 && (
          <EmptyState>{t("recapView.noSessionsYet")}</EmptyState>
        )}
        {tab === "sessions" &&
          recap.groups.length > 0 &&
          filtered.length === 0 && (
            <EmptyState>{t("recapView.noSessionMatchesThis")}</EmptyState>
          )}
        {tab === "sessions" && (
          <ul className="recap-list">
            {groups.map(({ orchestrator, subShells }) => {
              const open = expanded.has(orchestrator.run_id);
              const title = runTitle(orchestrator);
              return (
                <li key={orchestrator.run_id} className="recap-orch">
                  <div className="recap-head">
                    <Check run={orchestrator} selection={selection} />
                    {subShells.length > 0 ? (
                      <button
                        type="button"
                        className="row-caret"
                        aria-label={t(
                          open
                            ? "recapView.collapseTitle"
                            : "recapView.expandTitle",
                          { title }
                        )}
                        aria-expanded={open}
                        onClick={() => toggle(orchestrator.run_id)}
                      >
                        {open ? (
                          <CaretDown className="ic" aria-hidden="true" />
                        ) : (
                          <CaretRight className="ic" aria-hidden="true" />
                        )}
                      </button>
                    ) : (
                      <span
                        className="row-caret row-caret--none"
                        aria-hidden="true"
                      >
                        <CaretRight className="ic" />
                      </span>
                    )}
                    {actions.renamingId === orchestrator.run_id ? (
                      <RowRename run={orchestrator} actions={actions} />
                    ) : (
                      <>
                        <button
                          type="button"
                          className="recap-open"
                          onClick={() =>
                            onOpenOrchestrator(orchestrator.run_id)
                          }
                        >
                          <span className="recap-title">{title}</span>
                          <StatusPill
                            status={displayStatus(orchestrator)}
                            lifecycle
                            active={isRunActive(orchestrator)}
                          />
                          <span className="recap-count">
                            {t("recapView.subShells", { n: subShells.length })}
                            {formatRowCost(orchestrator.cost_usd) &&
                              ` · ${formatRowCost(orchestrator.cost_usd)}`}
                          </span>
                        </button>
                        <RenameButton
                          run={orchestrator}
                          actions={actions}
                          selection={selection}
                        />
                      </>
                    )}
                  </div>
                  {open && (
                    <ul className="recap-subs">
                      {subShells.map((run) => (
                        <SubShellRow
                          key={run.run_id}
                          run={run}
                          onOpen={onOpenSubShell}
                          selection={selection}
                          actions={actions}
                        />
                      ))}
                    </ul>
                  )}
                </li>
              );
            })}
          </ul>
        )}
        {tab === "sessions" && (
          <Pager
            current={paged.current}
            pages={paged.pages}
            onPage={paged.setPage}
          />
        )}
        {tab === "sessions" && (
          <>
            <UnownedSection
              label={t("recapView.workers", { n: recap.workers.length })}
              paged={workers}
              onOpen={onOpenSubShell}
              selection={selection}
              actions={actions}
            />
            <UnownedSection
              label={t("recapView.otherSessions", { n: recap.others.length })}
              paged={others}
              onOpen={onOpenSubShell}
              selection={selection}
              actions={actions}
            />
          </>
        )}
      </div>
      {trashConfirm && (
        <ConfirmDialog
          title={
            trashConfirm === "empty"
              ? t("recapView.emptyTheTrash")
              : t("recapView.deleteSessionForever", { count: checked.size })
          }
          body={
            trashConfirm === "empty"
              ? t("recapView.allSessionsInThe", { n: trash?.length ?? 0 })
              : t("recapView.theyAreDeletedFor")
          }
          confirmLabel={t(
            trashConfirm === "empty"
              ? "sessions:recapView.emptyTrash"
              : "sessions:recapView.deleteForever2"
          )}
          danger
          onCancel={() => setTrashConfirm(null)}
          onConfirm={() => void purgeOrEmpty()}
        />
      )}
      {confirming && (
        <ConfirmDialog
          title={t("recapView.deleteSession", { count: checked.size })}
          body={t("recapView.moveToTrashBody")}
          confirmLabel={t("shared.delete")}
          danger
          onCancel={() => setConfirming(false)}
          onConfirm={() => void deleteChecked()}
        />
      )}
    </section>
  );
}
