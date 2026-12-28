import "./SessionsPanel.scss";
import { useMemo, useRef, useState, type KeyboardEvent } from "react";
import { Plus } from "@phosphor-icons/react";
import type {
  Channel,
  ConnectionInfo,
  IdleCloseSeconds,
  RunSummary,
} from "@/globals/ts/types/ResInterfaces";
import ContextMenu from "@/components/sessions/contextMenu/ContextMenu";
import RunRow from "@/components/sessions/runRow/RunRow";
import { mergeResumed } from "@/services/RunsExternalService";
import { canFork } from "@/services/ConnectionsCapabilitiesService";
import { useNow } from "@/hooks/useNow";
import { useRunActions } from "@/hooks/useRunActions";
import { useContinueExternal } from "@/hooks/useContinueExternal";
import {
  contextMenuItems,
  type ContextMenuAction,
} from "@/services/ContextMenuItemsService";
import { displayStatus, repoName, runTitle } from "@/services/RunsService";
import { useTurnRead } from "@/hooks/useTurnRead";
import { isTurnUnread } from "@/services/RunsTurnReadService";
import {
  buildSidebarLists,
  idleLimits,
  lastActive,
  orchestratorColor,
} from "@/services/RunsTiersService";
import { relativeTime } from "@/utils/RelativeTimeUtils";
import { useTranslation } from "react-i18next";
import EmptyState from "@/components/ui/emptyState/EmptyState";
import Skeleton from "@/components/ui/skeleton/Skeleton";
import Button from "@/components/ui/button/Button";
import StatusText from "@/components/ui/statusText/StatusText";
import SectionLabel from "@/components/ui/sectionLabel/SectionLabel";
import PanelList from "@/components/ui/panelList/PanelList";
import Panel from "@/components/ui/panel/Panel";
import ListRow from "@/components/ui/listRow/ListRow";

export interface SessionsPanelProps {
  runs: RunSummary[];
  loading: boolean;
  fetchedAt: number;
  selectedId: string | null;
  onSelectRun: (runId: string) => void;
  error: string | null;
  connections?: ConnectionInfo[];
  connectionsLoading?: boolean;
  connectionsError: string | null;
  onSessionCreated: (run: RunSummary) => void;
  /** New session: open the idle home form. */
  onNewSession?: () => void;
  /** Re-fetch the run list right after a menu action. */
  onRefreshRuns?: () => void | Promise<void>;
  /** "Full recap" clicked. */
  onShowRecap?: () => void;
  /** "View diff" on a worker run: repo directory name and branch. */
  onOpenDiff?: (repo: string, branch: string) => void;
  /** Sessions were deleted or hidden: drop the selection if it was one of them. */
  onDeleted?: (runIds: string[]) => void;
  /** Channels of the project: the rows get a link badge when a session is in one. */
  channels?: Channel[];
  /** When the server closes an idle session (from the settings); the sections age by it. */
  idleClose?: IdleCloseSeconds;
}

interface MenuState {
  run: RunSummary;
  x: number;
  y: number;
}

export default function SessionsPanel({
  runs,
  loading,
  fetchedAt,
  selectedId,
  onSelectRun,
  error,
  connections,
  connectionsError,
  onSessionCreated,
  onNewSession,
  onRefreshRuns,
  onShowRecap,
  onOpenDiff,
  onDeleted,
  channels = [],
  idleClose,
}: SessionsPanelProps) {
  const { t } = useTranslation("sessions");
  const read = useTurnRead();
  const merged = useMemo(() => mergeResumed(runs), [runs]);
  const nowMs = useNow(runs.some((run) => displayStatus(run) === "running"));
  // The sections age by the clock or by the last fetch, whichever is later.
  const clockMs = Math.max(nowMs, fetchedAt);
  const lists = useMemo(
    () => buildSidebarLists(merged, clockMs, undefined, idleLimits(idleClose)),
    [merged, clockMs, idleClose]
  );
  const rows = useMemo(
    () => [
      ...lists.orchestratorNeeds,
      ...lists.orchestratorWorking,
      ...lists.workers,
      ...lists.recent,
    ],
    [lists]
  );
  const channelBadges = useMemo(() => {
    const map = new Map<string, { pending: number }>();
    for (const channel of channels) {
      if (channel.status === "closed") {
        continue;
      }
      for (const member of channel.members) {
        const current = map.get(member.id);
        map.set(member.id, {
          pending: (current?.pending ?? 0) + channel.pending,
        });
      }
    }
    return map;
  }, [channels]);
  const listRef = useRef<HTMLDivElement>(null);
  const actions = useRunActions({
    onRefreshRuns,
    onDeleted,
    returnFocus: () => listRef.current,
  });
  const [menu, setMenu] = useState<MenuState | null>(null);
  const continuing = useContinueExternal({
    onResumed: (run) => {
      onSessionCreated(run);
      void onRefreshRuns?.();
    },
    returnFocus: () => listRef.current,
  });
  const menuItems = useMemo(
    () =>
      menu
        ? contextMenuItems(menu.run, isTurnUnread(menu.run, read), {
            fork: canFork(
              connections?.find((item) => item.id === menu.run.connection)
            ),
          })
        : [],
    [menu, read, connections]
  );
  function openMenu(run: RunSummary, x: number, y: number) {
    setMenu({ run, x, y });
  }

  async function handleMenuAction(action: ContextMenuAction) {
    const target = menu?.run;
    setMenu(null);
    if (!target) {
      return;
    }
    if (action === "open") {
      onSelectRun(target.run_id);
      return;
    }
    if (action === "continue") {
      continuing.start(target);
      return;
    }
    if (action === "view-diff") {
      const repo = repoName(target.repo ?? "");
      if (repo && target.branch) {
        onOpenDiff?.(repo, target.branch);
      }
      return;
    }
    await actions.handle(target, action);
  }

  function handleKeyDown(event: KeyboardEvent<HTMLDivElement>) {
    if (event.key === "F10" && event.shiftKey) {
      event.preventDefault();
      const run = rows.find((item) => item.run_id === selectedId);
      if (!run) {
        return;
      }
      const rect = listRef.current
        ?.querySelector<HTMLElement>(".list-row.sel")
        ?.getBoundingClientRect();
      openMenu(run, rect?.left ?? 24, rect?.bottom ?? 48);
      return;
    }
    if (
      event.key !== "ArrowDown" &&
      event.key !== "ArrowUp" &&
      event.key !== "Enter"
    ) {
      return;
    }
    if (event.key === "Enter") {
      if (event.target === event.currentTarget && selectedId) {
        onSelectRun(selectedId);
      }
      return;
    }
    event.preventDefault();
    if (rows.length === 0) {
      return;
    }
    const index = rows.findIndex((run) => run.run_id === selectedId);
    let nextIndex: number;
    if (index < 0) {
      nextIndex = event.key === "ArrowDown" ? 0 : rows.length - 1;
    } else {
      nextIndex =
        event.key === "ArrowDown"
          ? Math.min(rows.length - 1, index + 1)
          : Math.max(0, index - 1);
    }
    const next = rows[nextIndex];
    if (next) {
      onSelectRun(next.run_id);
    }
  }

  function renderRow(run: RunSummary) {
    const runId = run.run_id;
    return (
      <RunRow
        key={runId}
        run={run}
        selected={runId === selectedId}
        fetchedAt={fetchedAt}
        nowMs={nowMs}
        renaming={runId === actions.renamingId}
        renameValue={actions.renameValue}
        onRenameChange={actions.setRenameValue}
        onRenameCommit={() => void actions.commitRename(run)}
        onRenameCancel={actions.cancelRename}
        onSelect={() => onSelectRun(runId)}
        onContextMenu={(x, y) => openMenu(run, x, y)}
        dotColor={orchestratorColor(runId)}
        yourTurn={isTurnUnread(run, read)}
        channel={channelBadges.get(runId)}
      />
    );
  }

  return (
    <Panel>
      <div className="new-session">
        <Button
          variant="primary"
          className="new-session__go"
          title={t("sessionsPanel.openTheNewSession")}
          onClick={() => onNewSession?.()}
        >
          <Plus className="ic" aria-hidden="true" />
          {t("common:general.newSession")}
        </Button>
      </div>
      {continuing.progress && <EmptyState>{continuing.progress}</EmptyState>}
      {(connectionsError || error) && (
        <StatusText variant="panel-error">
          {connectionsError ?? error}
        </StatusText>
      )}
      <PanelList
        ref={listRef}

        role="listbox"
        aria-label={t("sessionsPanel.runs")}
        tabIndex={0}
        onKeyDown={handleKeyDown}
      >
        {runs.length === 0 && loading && (
          <Skeleton label={t("sessionsPanel.loadingRuns")} rows={5} />
        )}
        <SectionLabel inList>
          <span>
            {t("sessionsPanel.orchestrator", {
              n:
                lists.orchestratorNeeds.length +
                lists.orchestratorWorking.length,
            })}
          </span>
        </SectionLabel>
        {lists.orchestratorNeeds.map((run) => renderRow(run))}
        {lists.orchestratorWorking.map((run) => renderRow(run))}
        <SectionLabel inList>
          <span>{t("sessionsPanel.worker", { n: lists.workers.length })}</span>
        </SectionLabel>
        {lists.workers.map((run) => renderRow(run))}
      </PanelList>
      <div className="sessions-recent">
        <SectionLabel>
          <span>{t("sessionsPanel.recent")}</span>
          <button
            type="button"
            className="sessions-recent__all"
            onClick={() => onShowRecap?.()}
          >
            {t("sessionsPanel.all")}
          </button>
        </SectionLabel>
        {lists.recent.map((run) => (
          <ListRow
            key={run.run_id}
            as="button"
            className="sessions-recent__row"
            selected={run.run_id === selectedId}
            onClick={() => onSelectRun(run.run_id)}
            onContextMenu={(event) => {
              event.preventDefault();
              openMenu(run, event.clientX, event.clientY);
            }}
          >
            <span className="l1">
              <span className="t">{runTitle(run)}</span>
              <span className="sessions-recent__time">
                {relativeTime(new Date(lastActive(run)).toISOString())}
              </span>
            </span>
          </ListRow>
        ))}
      </div>
      {menu && (
        <ContextMenu
          items={menuItems}
          x={menu.x}
          y={menu.y}
          label={t("runRow.actionsFor", { title: runTitle(menu.run) })}
          onAction={(action) => void handleMenuAction(action)}
          onClose={() => setMenu(null)}
        />
      )}
      {continuing.dialog}
      {actions.dialog}
    </Panel>
  );
}
