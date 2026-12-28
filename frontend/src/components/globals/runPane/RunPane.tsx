import type { ReactNode } from "react";
import type {
  ConnectionInfo,
  RunSummary,
} from "@/globals/ts/types/ResInterfaces";
import ChatView from "@/components/chat/chatView/ChatView";
import RunView from "@/components/runs/runView/RunView";
import { useTranslation } from "react-i18next";
import PaneMessage from "@/components/globals/paneMessage/PaneMessage";

interface RunPaneProps {
  run: RunSummary | null;
  runs: RunSummary[];
  /** Connection catalog: engine capabilities for the chat (fork, write guard). */
  connections?: ConnectionInfo[];
  onOpenRun: (runId: string) => void;
  onSessionClosed: () => void;
  onRefreshRuns?: () => void | Promise<void>;
  onDeleted?: (runIds: string[]) => void;
  onContinued?: (run: RunSummary) => void;
  onReopened?: (run: RunSummary) => void;
  /** A channel changed: refresh the sidebar badges. */
  onChannelsChanged?: () => void;
  /** Passed to the chat header (the repo card button). */
  headerExtra?: ReactNode;
  /** Passed to the chat: a column beside it, under its header. */
  aside?: ReactNode;
  /** The chat reports every live summary here: the run list and the card follow it. */
  onSummary?: (summary: RunSummary) => void;
  /** Whether this is a Trusted project: auto is offered only there. */
  trusted?: boolean;
}

/** The selected run: a chat for sessions, the event stream and terminal for everything else. */
export default function RunPane({
  run,
  runs,
  connections,
  onOpenRun,
  onSessionClosed,
  onRefreshRuns,
  onDeleted,
  onContinued,
  onReopened,
  onChannelsChanged,
  headerExtra,
  aside,
  onSummary,
  trusted = true,
}: RunPaneProps) {
  const { t } = useTranslation("globals");
  if (!run) {
    return (
      <PaneMessage
        title={t("runPane.noSessionSelected")}
        hint={t("runPane.pickARunFrom")}
      />
    );
  }
  if (run.kind === "session") {
    return (
      <ChatView
        key={run.run_id}
        run={run}
        runs={runs}
        connections={connections}
        onOpenRun={onOpenRun}
        onSessionClosed={onSessionClosed}
        onRefreshRuns={onRefreshRuns}
        onDeleted={onDeleted}
        onReopened={onReopened}
        onChannelsChanged={onChannelsChanged}
        headerExtra={headerExtra}
        aside={aside}
        onSummary={onSummary}
        trusted={trusted}
      />
    );
  }
  return (
    <RunView
      key={run.run_id}
      run={run}
      runs={runs}
      onOpenRun={onOpenRun}
      onContinued={onContinued}
    />
  );
}
