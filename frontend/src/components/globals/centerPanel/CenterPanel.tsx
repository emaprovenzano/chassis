import "./CenterPanel.scss";
import { ArrowLeft } from "@phosphor-icons/react";
import type { ReactNode } from "react";
import { useRepos } from "@/contexts/ReposContext";
import { useRepoChanges } from "@/hooks/useRepoChanges";
import { useMediaQuery } from "@/hooks/useMediaQuery";
import SessionCard from "@/components/sessions/sessionCard/SessionCard";
import type {
  ConnectionInfo,
  RunSummary,
} from "@/globals/ts/types/ResInterfaces";
import RecapView from "@/components/sessions/recapView/RecapView";
import RunPane from "@/components/globals/runPane/RunPane";
import { useTranslation } from "react-i18next";
import IconButton from "@/components/ui/iconButton/IconButton";
import PaneHeader from "@/components/globals/paneHeader/PaneHeader";
import Thread from "@/components/chat/thread/Thread";
import { CARD_DOCK_QUERY } from "@/utils/PhoneUtils";

interface CenterPanelProps {
  run: RunSummary | null;
  runs: RunSummary[];
  /** Connection catalog: engine capabilities for the open chat. */
  connections?: ConnectionInfo[];
  onOpenRun: (runId: string) => void;
  onSessionClosed: () => void;
  onContinued?: (run: RunSummary) => void;
  recapOpen?: boolean;
  onCloseRecap?: () => void;
  /** Recap: orchestrator clicked. */
  onOpenOrchestrator?: (runId: string) => void;
  /** Recap: sub-shell clicked. */
  onOpenSubShell?: (runId: string) => void;
  onReopened?: (run: RunSummary) => void;
  /** A channel changed in the open chat: refresh the sidebar badges. */
  onChannelsChanged?: () => void;
  /** Recap: sessions were deleted. */
  onDeleted?: (runIds: string[]) => void;
  onRefreshRuns?: () => void | Promise<void>;
  /** Opened from the Recap: offer the way back. */
  onBackToRecap?: () => void;
  /** Shown instead of "No session selected" when nothing is open. */
  home?: ReactNode;
  /** The first message of a session being started: the session's own header with it as the title. */
  homeTitle?: string;
  /** Every live summary of the open session: the run list and the card follow it. */
  onSummary?: (summary: RunSummary) => void;
  /** Name of the project folder, for a repo that is the root itself. */
  rootName?: string;
  /** The project folder's full path: the session card's quick actions open it. */
  projectRoot?: string;
  /** The side panel is open: the repo card collapses into a header button. */
  sidePanelOpen?: boolean;
  /** A repo's changes were clicked in the repo card: open the diff modal. */
  onOpenDiff?: (repo: string, head: string) => void;
  /** Whether this is a Trusted project: auto is offered only there. */
  trusted?: boolean;
}

export default function CenterPanel({
  run,
  runs,
  connections,
  onOpenRun,
  onSessionClosed,
  onContinued,
  recapOpen = false,
  onCloseRecap,
  onOpenOrchestrator,
  onOpenSubShell,
  onReopened,
  onChannelsChanged,
  onDeleted,
  onRefreshRuns,
  onBackToRecap,
  home,
  homeTitle,
  onSummary,
  rootName = "",
  projectRoot = "",
  sidePanelOpen = false,
  onOpenDiff,
  trusted = true,
}: CenterPanelProps) {
  const { t } = useTranslation("globals");
  const repos = useRepos();
  const changes = useRepoChanges(repos);
  const openDiff = onOpenDiff ?? (() => undefined);
  // The rule is the window's width: under 1300 px the card is the header button.
  const roomy = useMediaQuery(CARD_DOCK_QUERY);
  const card = {
    projectRoot,
    rootName,
    repos,
    changes,
    onOpenDiff: openDiff,
  };
  if (recapOpen) {
    return (
      <main className="center">
        <RecapView
          runs={runs}
          onOpenOrchestrator={(id) => (onOpenOrchestrator ?? onOpenRun)(id)}
          onOpenSubShell={(id) => (onOpenSubShell ?? onOpenRun)(id)}
          onClose={() => onCloseRecap?.()}
          onDeleted={onDeleted}
          onRefreshRuns={onRefreshRuns}
        />
      </main>
    );
  }

  if (!run && home) {
    // A session being started: the session's own header and skeleton, so the page
    // around the message does not move when the session opens.
    if (homeTitle !== undefined) {
      return (
        <main className="center">
          <PaneHeader>
            <h1 title={homeTitle}>{homeTitle}</h1>
            {!roomy && <SessionCard variant="button" {...card} />}
          </PaneHeader>
          <div className="chat-split">
            <div className="chat-main">
              <div className="chat-body">
                <div className="scroll">
                  <Thread className="chat-thread">{home}</Thread>
                </div>
              </div>
            </div>
            {roomy && <SessionCard variant="docked" {...card} />}
          </div>
        </main>
      );
    }
    return (
      <main className="center">
        {!roomy && (
          <PaneHeader className="pane-header--end">
            <SessionCard variant="button" {...card} />
          </PaneHeader>
        )}
        <div className="center__home">
          <div className="center__home-body">{home}</div>
          {roomy && <SessionCard variant="docked" {...card} />}
        </div>
      </main>
    );
  }

  return (
    <main className="center">
      {onBackToRecap && (
        <PaneHeader>
          <IconButton
            onClick={onBackToRecap}
            aria-label={t("centerPanel.backToRecap")}
            title={t("centerPanel.backToRecap")}
          >
            <ArrowLeft className="ic" aria-hidden="true" />
          </IconButton>
          <h1>{t("common:general.recap")}</h1>
        </PaneHeader>
      )}
      <div className="center__run">
        <RunPane
          run={run}
          runs={runs}
          connections={connections}
          trusted={trusted}
          onOpenRun={onOpenRun}
          onSessionClosed={onSessionClosed}
          onRefreshRuns={onRefreshRuns}
          onDeleted={onDeleted}
          onContinued={onContinued}
          onReopened={onReopened}
          onChannelsChanged={onChannelsChanged}
          onSummary={onSummary}
          headerExtra={
            run &&
            !(roomy && !sidePanelOpen) && (
              <SessionCard variant="button" run={run} {...card} />
            )
          }
          aside={
            run &&
            roomy &&
            !sidePanelOpen && (
              <SessionCard variant="docked" run={run} {...card} />
            )
          }
        />
      </div>
    </main>
  );
}
