import "./ChatView.scss";
import {
  Fragment,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";
import type { ChassisEvent } from "@/globals/ts/types/DataInterfaces";
import type {
  ConnectionInfo,
  RunSummary,
} from "@/globals/ts/types/ResInterfaces";
import {
  buildTimeline,
  groupTurns,
  waitingDrafts,
  type TimelineNode,
  type TimelineToolNode,
  type TimelineTurn,
} from "@/utils/TimelineUtils";
import ProviderBadge from "@/components/sessions/providerBadge/ProviderBadge";
import { displayStatus, formatClockTime } from "@/services/RunsService";
import { effortOptions } from "@/services/SessionsService";
import ApprovalCard from "@/components/chat/approvalCard/ApprovalCard";
import ClosedBar from "@/components/chat/closedBar/ClosedBar";
import Composer from "@/components/chat/composer/Composer";
import ActivityLine from "@/components/chat/activityLine/ActivityLine";
import { deriveActivity } from "@/utils/ActivityUtils";
import AnswerTools from "@/components/chat/answerTools/AnswerTools";
import {
  buildExport,
  downloadMarkdown,
  exportFilename,
  hasAnswer,
  notifyNothingToExport,
  type ExportScope,
} from "@/services/ExportMarkdownService";
import { useHistory } from "@/hooks/useHistory";
import { useModelName } from "@/hooks/useModelName";
import Markdown from "@/components/chat/markdown/Markdown";
import { type ApprovalCardState } from "@/services/SessionsApprovalsService";
import { useTranslation } from "react-i18next";
import Badge from "@/components/ui/badge/Badge";
import EmptyState from "@/components/ui/emptyState/EmptyState";
import Skeleton from "@/components/ui/skeleton/Skeleton";
import Button from "@/components/ui/button/Button";
import ChatNode from "./ChatNode";
import DraftDock from "@/components/chat/draftDock/DraftDock";
import QuestionDock from "@/components/chat/questionDock/QuestionDock";
import TurnWork from "@/components/chat/turnWork/TurnWork";
import SessionMenu from "./SessionMenu";
import RenameInput from "@/components/sessions/renameInput/RenameInput";
import { useRunActions } from "@/hooks/useRunActions";
import { useApprovalDecisions } from "@/hooks/useApprovalDecisions";
import { useChannelActions } from "@/hooks/useChannelActions";
import { useSessionStream } from "@/hooks/useSessionStream";
import { useThreadScroll } from "@/hooks/useThreadScroll";
import Thread from "@/components/chat/thread/Thread";
import JumpToLatest from "@/components/chat/jumpToLatest/JumpToLatest";
import PaneHeader from "@/components/globals/paneHeader/PaneHeader";
import SidePanel from "@/components/ui/sidePanel/SidePanel";
import SubagentPanel from "@/components/sessions/subagentPanel/SubagentPanel";
import StartingSession from "@/components/home/startingSession/StartingSession";
import UserBubble from "@/components/chat/userBubble/UserBubble";
import { useStartingSession } from "@/contexts/StartingSessionContext";
import { RevealToolProvider } from "@/contexts/RevealToolContext";
import { modelSection } from "@/utils/ModelNameUtils";
import { permissionModesOf } from "@/services/ConnectionsCapabilitiesService";
import i18n from "@/libs/lang/i18n";

interface ChatViewProps {
  run: RunSummary;
  runs: RunSummary[];
  /** Connection catalog: what the session's engine can do (fork, write guard). */
  connections?: ConnectionInfo[];
  onOpenRun: (runId: string) => void;
  onSessionClosed: () => void;
  /** Re-fetch the run list after a menu action (rename, pin...). */
  onRefreshRuns?: () => void | Promise<void>;
  /** The session was deleted from its menu: drop the selection. */
  onDeleted?: (runIds: string[]) => void;
  /** A closed session was reopened; the caller refreshes its run list. */
  onReopened?: (run: RunSummary) => void;
  /** A channel changed (draft sent, message delivered): refresh the sidebar badges. */
  onChannelsChanged?: () => void;
  /** Header buttons that belong to the workbench (the repo card), before the session menu. */
  headerExtra?: ReactNode;
  /** A column beside the conversation, under the header (the docked repo card). */
  aside?: ReactNode;
  /** Every live summary of the session socket, so the run list and the card follow it. */
  onSummary?: (summary: RunSummary) => void;
  /** Whether this is a Trusted project: auto is offered only there. */
  trusted?: boolean;
}

function sessionTitle(run: RunSummary): string {
  const title = run.title?.trim();
  if (title) {
    return title;
  }
  return run.task && run.task !== "session"
    ? run.task
    : i18n.t("common:general.newSession");
}
function historyTimelineEvents(pages: ChassisEvent[][]): ChassisEvent[] {
  return pages.flat();
}

/** A tool call anywhere in the loaded turns (a subagent's children included). */
function findToolCall(
  nodes: TimelineNode[],
  toolCallId: string
): TimelineToolNode | null {
  for (const node of nodes) {
    if (node.type !== "tool") {
      continue;
    }
    if (node.call.toolCallId === toolCallId) {
      return node;
    }
    const nested = findToolCall(node.children, toolCallId);
    if (nested) {
      return nested;
    }
  }
  return null;
}

/** The name a subagent panel shows: the agent's own name, else its description. */
function subagentTitle(node: TimelineToolNode): string {
  const input = node.call.rawInput ?? {};
  const named =
    node.call.view?.label ||
    (typeof input.subagent_type === "string" ? input.subagent_type : "");
  const description =
    typeof input.description === "string" ? input.description : "";
  return named || description || "Subagent";
}

function specName(path: string): string {
  return path.split("/").at(-1)?.replace(/\.md$/, "") ?? path;
}

/**
 * Center panel for ``kind === "session"`` runs: streamed chat thread with
 * reused tool cards, inline approvals and the composer.
 */
export default function ChatView({
  run,
  runs,
  connections,
  onOpenRun,
  onSessionClosed,
  onRefreshRuns,
  onDeleted,
  onReopened,
  onChannelsChanged,
  headerExtra,
  aside,
  onSummary,
  trusted = true,
}: ChatViewProps) {
  const { t } = useTranslation("chat");
  const starting = useStartingSession();
  const startingHere =
    starting !== null &&
    starting.runId === run.run_id &&
    starting.done !== true;
  const history = useHistory(run.run_id);
  const {
    events,
    loaded,
    liveSummary,
    setLiveSummary,
    liveText,
    approvals,
    dispatchApprovals,
  } = useSessionStream(run.run_id);
  // The card beside the chat follows the same live summary as the chat.
  useEffect(() => {
    if (liveSummary) {
      onSummary?.(liveSummary);
    }
  }, [liveSummary, onSummary]);
  // The start message survives the handover until the run's first event arrives, so the thread
  // never goes empty between the starting page and the chat. The context keeps it.
  const startText =
    starting !== null && starting.runId === run.run_id ? starting.text : null;
  const startAttachments =
    starting !== null && starting.runId === run.run_id
      ? starting.attachments
      : undefined;
  const { busyApproval, decide } = useApprovalDecisions(
    run.run_id,
    dispatchApprovals
  );
  const channelActions = useChannelActions(onChannelsChanged);
  const menuButtonRef = useRef<HTMLButtonElement>(null);
  const actions = useRunActions({
    onRefreshRuns,
    onDeleted,
    returnFocus: () => menuButtonRef.current,
  });

  const summary = liveSummary ?? run;
  const modelNamed = useModelName();
  const status = displayStatus(summary);
  const waiting = status === "waiting";
  const title = sessionTitle(summary);
  const closed = status === "done";
  // After a restart a session has no engine until it is resumed: the user does it, explicitly.
  const inactive =
    !closed && summary.kind === "session" && summary.live === false;
  const timeline = useMemo(() => buildTimeline(events), [events]);
  const draftsWaiting = useMemo(() => waitingDrafts(timeline), [timeline]);
  const historyTimelines = useMemo(
    () => history.pages.map((page) => buildTimeline(page)),
    [history.pages]
  );
  const hasHistory = historyTimelines.length > 0;
  /** The handover happened but the run has no event yet: the thread keeps the start message. */
  const showStartBubble =
    !startingHere &&
    startText !== null &&
    events.length === 0 &&
    liveText.length === 0 &&
    !hasHistory;
  const activity = deriveActivity(
    events,
    status === "running" || waiting,
    approvals.some((card) => card.decision === null),
    summary.awaiting_reply === true,
    liveText.length > 0
  );
  const startedDate = new Date(run.started_at);
  const startedLabel = Number.isNaN(startedDate.getTime())
    ? ""
    : ` · ${startedDate.toLocaleDateString()}`;
  const lastResultSeq = Math.max(
    summary.last_result_seq ?? -1,
    ...events
      .filter((event) => event.type === "turn_end")
      .map((event) => event.seq)
  );
  const { scrollRef, atBottom, handleScroll, jumpToLatest, loadEarlier } =
    useThreadScroll({
      runId: run.run_id,
      timeline,
      historyTimelines,
      liveText,
      approvals,
      status,
      activityLabel: activity?.label,
      lastResultSeq,
      loaded,
      loadMore: history.loadMore,
    });

  // An approval sits in the thread in place of the tool call it asks about; one whose call is not
  // in the loaded window goes after the last message.
  const approvalsByTool = new Map<string, ApprovalCardState[]>();
  const toolIds = new Set(
    timeline.flatMap((node) =>
      node.type === "tool" ? [node.call.toolCallId] : []
    )
  );
  const looseApprovals: ApprovalCardState[] = [];
  for (const card of approvals) {
    if (card.tool_use_id && toolIds.has(card.tool_use_id)) {
      approvalsByTool.set(card.tool_use_id, [
        ...(approvalsByTool.get(card.tool_use_id) ?? []),
        card,
      ]);
    } else {
      looseApprovals.push(card);
    }
  }
  // A subagent opens in the panel beside the chat; the card asks for it too.
  const [subagentId, setSubagentId] = useState<string | null>(null);
  const revealActions = useMemo(
    () => ({ openSubagent: setSubagentId, canOpenSubagent: true }),
    [setSubagentId]
  );
  const turns = groupTurns(timeline, events, {
    live: status === "running" || waiting,
    approvalToolIds: new Set(approvalsByTool.keys()),
  });
  /** The open subagent, found in the loaded turns (the panel follows the live stream). */
  const subagent = useMemo(
    () =>
      subagentId
        ? findToolCall([...timeline, ...historyTimelines.flat()], subagentId)
        : null,
    [subagentId, timeline, historyTimelines]
  );
  const historyTurns = historyTimelines.map((nodes, page) =>
    groupTurns(nodes, history.pages[page])
  );
  const pendingCards = approvals.filter((card) => card.decision === null);
  const firstPending = pendingCards[0];
  const pendingCount = pendingCards.length;

  function renderApproval(card: ApprovalCardState) {
    return (
      <ApprovalCard
        key={card.approval_id}
        approval={card}
        global={card.approval_id === firstPending?.approval_id}
        who={
          summary.model
            ? modelNamed(summary.connection, summary.model)
            : undefined
        }
        root={summary.cwd}
        busy={busyApproval !== null}
        onDecide={(approvalId, decision, message) =>
          void decide(approvalId, decision, message)
        }
      />
    );
  }

  function scrollToApproval(approvalId: string) {
    document
      .getElementById(`approval-${approvalId}`)
      ?.scrollIntoView({ block: "center", behavior: "smooth" });
  }
  // Copy and export sit under the last answer once the turn is over (not while it runs or waits).
  const showAnswerTools =
    status !== "running" && !waiting && !liveText && hasAnswer(events);
  const answerActions = {
    getEvents: () => [...historyTimelineEvents(history.pages), ...events],
    title,
    onEmpty: notifyNothingToExport,
  };

  function exportMarkdown(scope: ExportScope) {
    const all = [...historyTimelineEvents(history.pages), ...events];
    const text = buildExport(all, scope, title);
    if (text === null) {
      notifyNothingToExport();
      return;
    }
    downloadMarkdown(exportFilename(title, scope), text);
  }
  /**
   * A turn: its user message, the "worked for" row with the folded work, then what stays visible.
   * The answer says its author only when the model changed since the previous turn; otherwise
   * model and time show on hover, under the answer.
   */
  function renderTurns(
    nodes: TimelineNode[],
    grouped: TimelineTurn[],
    prefix: string,
    previousModel: string | null,
    actionsAt = -1
  ) {
    let before = previousModel;
    const renderNode = (index: number, header = false, model?: string) => {
      const node = nodes[index];
      const asking =
        node.type === "tool"
          ? (approvalsByTool.get(node.call.toolCallId) ?? []).filter(
              (card) => card.decision === null
            )
          : [];
      // The card stands for its call while it waits; once answered, the call's row takes its place.
      return (
        <Fragment key={`${prefix}-${index}`}>
          {asking.length > 0 ? (
            asking.map(renderApproval)
          ) : (
            <ChatNode
              node={node}
              previous={nodes[index - 1]}
              next={nodes[index + 1]}
              header={header}
              {...chatNodeProps}
              summary={model ? { ...summary, model } : summary}
            />
          )}
        </Fragment>
      );
    };
    return grouped.map((turn, at) => {
      const model = turn.model ?? undefined;
      const changed =
        model !== undefined && before !== null && before !== model;
      before = model ?? before;
      const answer = turn.answer === null ? null : nodes[turn.answer];
      const time =
        answer?.type === "event" ? formatClockTime(answer.event.ts) : "";
      const meta = [
        modelNamed(summary.connection, model ?? summary.model),
        time,
      ]
        .filter(Boolean)
        .join(" · ");
      return (
        <Fragment
          key={`${prefix}-${[...turn.head, ...turn.folded, ...turn.shown][0]}`}
        >
          {turn.head.map((index) => renderNode(index))}
          {turn.folded.length > 0 && (
            <TurnWork
              finished={turn.finished}
              durationS={turn.durationS}
              tools={turn.tools}
            >
              {turn.folded.map((index) => renderNode(index))}
            </TurnWork>
          )}
          {turn.shown.map((index) =>
            index === turn.answer ? (
              <Fragment key={`${prefix}-${index}`}>
                {renderNode(index, changed, model)}
                <AnswerTools
                  meta={changed ? undefined : meta}
                  actions={at === actionsAt ? answerActions : undefined}
                />
              </Fragment>
            ) : (
              renderNode(index)
            )
          )}
        </Fragment>
      );
    });
  }
  const chatNodeProps = {
    summary,
    runs,
    connections: connections ?? [],
    onOpenRun,
    onConfirmDraft: channelActions.confirmDraft,
    onCancelDraft: channelActions.cancelDraft,
  };

  return (
    <RevealToolProvider actions={revealActions}>
      <section
        className="chat-view"
        aria-label={t("chatView.session", { title })}
      >
        <PaneHeader>
          {actions.renamingId === run.run_id ? (
            <RenameInput
              label={t("sessions:runRow.rename", { title })}
              value={actions.renameValue}
              onChange={actions.setRenameValue}
              onCommit={() => void actions.commitRename(summary)}
              onCancel={actions.cancelRename}
            />
          ) : (
            <h1 title={title}>{title}</h1>
          )}
          {summary.spec && (
            <Badge mono title={summary.spec}>
              {specName(summary.spec)}
              {summary.branch && (
                <span className="spec-chip__branch">{summary.branch}</span>
              )}
            </Badge>
          )}
          <ProviderBadge
            connection={summary.connection}
            harness={summary.harness}
            model={summary.model}
          />{" "}
          {headerExtra}
          <SessionMenu
            run={run}
            connections={connections ?? []}
            actions={actions}
            buttonRef={menuButtonRef}
            onExport={() => exportMarkdown("all")}
            onClosed={onSessionClosed}
          />
        </PaneHeader>
        <div className="chat-split">
          <div className="chat-main">
            <div className="chat-body">
              <div className="scroll" ref={scrollRef} onScroll={handleScroll}>
                <Thread className="chat-thread">
                  {startingHere ? (
                    <StartingSession
                      text={starting.text}
                      attachments={starting.attachments}
                      agent={starting.agent}
                      stage={starting.stage}
                    />
                  ) : !loaded ? (
                    <>
                      {showStartBubble && (
                        <UserBubble attachments={startAttachments}>
                          {startText}
                        </UserBubble>
                      )}
                      <Skeleton
                        className="chat-thread__loading"
                        label={t("chatView.loading")}
                      />
                    </>
                  ) : (
                    <>
                      {history.hasMore && (
                        <Button
                          className="load-earlier"
                          disabled={history.loading}
                          onClick={loadEarlier}
                        >
                          {t("chatView.load20EarlierMessages")}
                        </Button>
                      )}
                      {historyTimelines.map((nodes, page) =>
                        renderTurns(
                          nodes,
                          historyTurns[page],
                          `h-${page}`,
                          historyTurns[page - 1]?.at(-1)?.model ?? null
                        )
                      )}
                      {hasHistory && (
                        <div className="history-divider" role="separator">
                          {t("chatView.continuedFromTerminal")}
                          {startedLabel}
                        </div>
                      )}
                      {showStartBubble && (
                        <UserBubble attachments={startAttachments}>
                          {startText}
                        </UserBubble>
                      )}
                      {timeline.length === 0 &&
                        !hasHistory &&
                        !liveText &&
                        approvals.length === 0 &&
                        !showStartBubble && (
                          <EmptyState>
                            {t("chatView.sendAMessageTo")}
                          </EmptyState>
                        )}
                      {renderTurns(
                        timeline,
                        turns,
                        "l",
                        historyTurns.at(-1)?.at(-1)?.model ?? null,
                        showAnswerTools
                          ? turns.findLastIndex((turn) => turn.answer !== null)
                          : -1
                      )}
                      {liveText && (
                        <div className="msg-a msg-a--live">
                          <Markdown text={liveText} />
                          <span className="caret" aria-hidden="true" />
                        </div>
                      )}
                      {looseApprovals.map(renderApproval)}
                      {activity && <ActivityLine activity={activity} />}
                    </>
                  )}
                </Thread>
              </div>
              {!startingHere && !atBottom && (
                <JumpToLatest onClick={jumpToLatest}>
                  {t("chatView.jumpToLatest")}
                </JumpToLatest>
              )}
            </div>
            {!startingHere && draftsWaiting.length > 0 && (
              <DraftDock
                draftsWaiting={draftsWaiting}
                currentSessionId={summary.run_id}
                connections={connections ?? []}
                onOpenRun={onOpenRun}
                onConfirmDraft={channelActions.confirmDraft}
                onCancelDraft={channelActions.cancelDraft}
                runs={runs}
              />
            )}
            {!startingHere && summary.question && (
              <QuestionDock
                key={summary.question.id}
                sessionId={summary.run_id}
                question={summary.question}
                busy={status === "running" || status === "waiting"}
                hasDrafts={draftsWaiting.length > 0}
              />
            )}
            {!startingHere && firstPending && (
              <button
                type="button"
                className="pending-link"
                onClick={() => scrollToApproval(firstPending.approval_id)}
              >
                <Badge variant="attention" dot="attention" pulse>
                  {t("chatView.approvalWaiting", { count: pendingCount })}
                </Badge>
              </button>
            )}
            {!startingHere &&
              (closed || inactive ? (
                <ClosedBar
                  sessionId={run.run_id}
                  inactive={inactive}
                  interrupted={summary.interrupted === true}
                  onReopened={(reopened) => {
                    setLiveSummary(reopened);
                    onReopened?.(reopened);
                  }}
                />
              ) : (
                <Composer
                  key={run.run_id}
                  sessionId={run.run_id}
                  summary={summary}
                  efforts={effortOptions(
                    connections ?? [],
                    summary.connection,
                    summary.model
                  )}
                  permissionModes={permissionModesOf(
                    connections ?? [],
                    summary.connection
                  )}
                  trusted={trusted}
                  modelSection={modelSection(
                    connections ?? [],
                    summary.connection,
                    summary.model
                  )}
                  agentSource={
                    connections?.find(
                      (connection) => connection.id === summary.connection
                    )?.harness_label
                  }
                />
              ))}
          </div>
          {subagent && (
            <>
              <div
                className="chat-panel-backdrop"
                aria-hidden="true"
                onClick={() => setSubagentId(null)}
              />
              <SidePanel
                title={subagentTitle(subagent)}
                onClose={() => setSubagentId(null)}
              >
                <SubagentPanel
                  node={subagent}
                  summary={summary}
                  runs={runs}
                  onOpenRun={onOpenRun}
                />
              </SidePanel>
            </>
          )}
          {!subagent && aside}
        </div>
      </section>
    </RevealToolProvider>
  );
}
