import "./EventStream.scss";
import ChannelKicker from "@/components/chat/channelKicker/ChannelKicker";
import {
  useCallback,
  useEffect,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";
import {
  CaretDown,
  ChatText,
  CheckCircle,
  XCircle,
} from "@phosphor-icons/react";
import { chunkText } from "@/utils/AcpContentUtils";
import type { ChassisEvent } from "@/globals/ts/types/DataInterfaces";
import type { RunSummary } from "@/globals/ts/types/ResInterfaces";
import { followRun, getEvents } from "@/services/RunsService";
import ActivityLine from "@/components/chat/activityLine/ActivityLine";
import { deriveActivity } from "@/utils/ActivityUtils";
import EventNode from "@/components/chat/eventNode/EventNode";
import GateCard from "@/components/chat/gateCard/GateCard";
import { assistantHeaderFlags } from "@/services/EventFlowService";
import PlanCard from "@/components/chat/planCard/PlanCard";
import {
  formatElapsed,
  formatRowCost,
  runDuration,
} from "@/services/RunsService";
import {
  buildTimeline,
  mergeEvents,
  type TimelineNode,
} from "@/utils/TimelineUtils";
import EmptyState from "@/components/ui/emptyState/EmptyState";
import ToolCard from "@/components/runs/toolCard/ToolCard";
import Thread from "@/components/chat/thread/Thread";
import JumpToLatest from "@/components/chat/jumpToLatest/JumpToLatest";
import { useTranslation } from "react-i18next";

const BOTTOM_THRESHOLD_PX = 32;
const HISTORY_EVENT_LIMIT = 5000;

interface EventStreamProps {
  runId: string;
  summary: RunSummary;
  runs: RunSummary[];
  onOpenRun: (runId: string) => void;
  onEventCount?: (count: number) => void;
}

function ResultFooter({
  summary,
  failed,
}: {
  summary: RunSummary;
  failed: boolean;
}) {
  const { t } = useTranslation("runs");
  const cost = formatRowCost(summary.cost_usd);

  return (
    <div className={`result${failed ? " result--error" : ""}`}>
      <span className={`result__status ${failed ? "err-ic" : "ok-ic"}`}>
        {failed ? (
          <XCircle className="ic" aria-hidden="true" />
        ) : (
          <CheckCircle className="ic" aria-hidden="true" />
        )}
        {failed ? t("eventStream.failed") : t("eventStream.completed")}
      </span>
      {summary.num_turns !== null && (
        <span>{t("eventStream.turns", { n: summary.num_turns })}</span>
      )}
      <span>{formatElapsed(runDuration(summary))}</span>
      {cost && <span>{cost}</span>}
      <span className="right">exit {failed ? 1 : 0}</span>
    </div>
  );
}

function TimelineNodeView({
  node,
  previous,
  next,
  header,
  summary,
  runs,
  onOpenRun,
}: {
  node: TimelineNode;
  previous: TimelineNode | undefined;
  next: TimelineNode | undefined;
  header: boolean;
  summary: RunSummary;
  runs: RunSummary[];
  onOpenRun: (runId: string) => void;
}): ReactNode {
  if (node.type === "plan") {
    return <PlanCard entries={node.entries} />;
  }
  if (node.type === "channel") {
    if (node.item.kind === "gate" && node.item.gate) {
      return <GateCard gate={node.item.gate} />;
    }
    return (
      <div className={`chan-stream is-${node.item.status ?? "delivered"}`}>
        <ChannelKicker />
        {node.item.from_title && (
          <span className="stream-from">{node.item.from_title}</span>
        )}
        <span>{node.item.text ?? node.item.reason ?? ""}</span>
      </div>
    );
  }
  if (node.type === "tool") {
    return (
      <ToolCard
        node={node}
        summary={summary}
        runs={runs}
        onOpenRun={onOpenRun}
      />
    );
  }
  return (
    <EventNode
      node={node}
      previous={previous}
      next={next}
      header={header}
      summary={summary}
    />
  );
}

function findTaskPrompt(events: ChassisEvent[]): ChassisEvent | null {
  return (
    events.find(
      (event) =>
        event.update?.sessionUpdate === "user_message_chunk" &&
        event.parent_tool_call_id === null &&
        Boolean(chunkText(event.update))
    ) ?? null
  );
}

export default function EventStream({
  runId,
  summary,
  runs,
  onOpenRun,
  onEventCount,
}: EventStreamProps) {
  const { t } = useTranslation("runs");
  const [events, setEvents] = useState<ChassisEvent[]>([]);
  const [liveSummary, setLiveSummary] = useState<RunSummary | null>(null);
  const [atBottom, setAtBottom] = useState(true);
  const scrollRef = useRef<HTMLDivElement>(null);
  const stickToBottom = useRef(true);

  useEffect(() => {
    let active = true;
    const close = followRun(runId, {
      onSnapshot: (message) => {
        setEvents((current) => mergeEvents(current, message.events));
        setLiveSummary(message.summary);
      },
      onEvents: (incoming) => {
        setEvents((current) => mergeEvents(current, incoming));
      },
      onSummary: (next) => {
        setLiveSummary(next);
      },
    });
    // The socket snapshot only carries the last events; backfill the full log.
    getEvents(runId, -1, HISTORY_EVENT_LIMIT)
      .then((history) => {
        if (active) {
          setEvents((current) => mergeEvents(current, history));
        }
      })
      .catch(() => {
        // The live socket still delivers the tail of the log.
      });
    return () => {
      active = false;
      close();
    };
  }, [runId]);

  useEffect(() => {
    onEventCount?.(events.length);
  }, [events.length, onEventCount]);

  const prompt = useMemo(() => findTaskPrompt(events), [events]);
  const timeline = useMemo(
    () =>
      buildTimeline(
        prompt ? events.filter((event) => event !== prompt) : events
      ),
    [events, prompt]
  );
  const activeSummary = liveSummary ?? summary;
  const headerFlags = assistantHeaderFlags(timeline);
  const turnEnd = useMemo(
    () =>
      [...events].reverse().find((event) => event.type === "turn_end") ?? null,
    [events]
  );
  const finished =
    turnEnd !== null ||
    ["done", "error", "lost"].includes(activeSummary.effective_status);
  const activity = deriveActivity(
    events,
    activeSummary.effective_status === "running",
    false,
    activeSummary.awaiting_reply === true
  );
  const failed =
    turnEnd?.turn?.is_error ??
    ["error", "lost"].includes(activeSummary.effective_status);

  useLayoutEffect(() => {
    const element = scrollRef.current;
    if (element && stickToBottom.current) {
      element.scrollTop = element.scrollHeight;
    }
  }, [timeline, prompt, finished, activity?.label]);

  function handleScroll() {
    const element = scrollRef.current;
    if (!element) {
      return;
    }
    const distance =
      element.scrollHeight - element.scrollTop - element.clientHeight;
    const stick = distance <= BOTTOM_THRESHOLD_PX;
    stickToBottom.current = stick;
    setAtBottom(stick);
  }

  const jumpToLatest = useCallback(() => {
    const element = scrollRef.current;
    if (!element) {
      return;
    }
    stickToBottom.current = true;
    setAtBottom(true);
    element.scrollTop = element.scrollHeight;
  }, []);

  useEffect(() => {
    function handleKeyDown(event: KeyboardEvent) {
      if (event.ctrlKey && event.key === "End") {
        event.preventDefault();
        jumpToLatest();
      }
    }
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [jumpToLatest]);

  return (
    <div className="event-stream">
      <div className="scroll" ref={scrollRef} onScroll={handleScroll}>
        <Thread>
          {prompt && (
            <div className="tool">
              <div className="th">
                <CaretDown className="ic chev" aria-hidden="true" />
                <span className="tn">
                  <ChatText className="ic" aria-hidden="true" />
                  {t("eventStream.taskPrompt")}
                </span>
                <span className="sum sum--ui">{chunkText(prompt.update)}</span>
              </div>
            </div>
          )}
          {timeline.length === 0 && !prompt && (
            <EmptyState>{t("eventStream.waitingForEvents")}</EmptyState>
          )}
          {timeline.map((node, index) => (
            <TimelineNodeView
              key={`${node.type === "event" ? node.event.seq : node.seq}-${index}`}
              node={node}
              previous={timeline[index - 1]}
              next={timeline[index + 1]}
              header={headerFlags[index]}
              summary={activeSummary}
              runs={runs}
              onOpenRun={onOpenRun}
            />
          ))}
          {activity && <ActivityLine activity={activity} />}
          {finished && <ResultFooter summary={activeSummary} failed={failed} />}
        </Thread>
      </div>
      {!atBottom && (
        <JumpToLatest onClick={jumpToLatest}>
          {t("eventStream.jumpToLatest")}
          <kbd>Ctrl End</kbd>
        </JumpToLatest>
      )}
    </div>
  );
}
