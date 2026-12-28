import type {
  ConnectionInfo,
  RunSummary,
} from "@/globals/ts/types/ResInterfaces";
import type {
  ChannelScope,
  ChannelTargetSpec,
} from "@/globals/ts/types/DataInterfaces";
import ToolCard from "@/components/runs/toolCard/ToolCard";
import { type TimelineNode } from "@/utils/TimelineUtils";
import PlanCard from "@/components/chat/planCard/PlanCard";
import ChannelCard from "@/components/chat/channelCard/ChannelCard";
import ChannelNotice from "@/components/chat/channelNotice/ChannelNotice";
import GateCard from "@/components/chat/gateCard/GateCard";
import EventNode from "@/components/chat/eventNode/EventNode";

interface ChatNodeProps {
  node: TimelineNode;
  previous: TimelineNode | undefined;
  next: TimelineNode | undefined;
  header: boolean;
  summary: RunSummary;
  runs: RunSummary[];
  connections: ConnectionInfo[];
  onOpenRun: (runId: string) => void;
  onConfirmDraft: (
    draftId: string,
    target: ChannelTargetSpec,
    text: string,
    scope?: ChannelScope
  ) => Promise<void>;
  onCancelDraft: (draftId: string, scope?: ChannelScope) => Promise<void>;
}

export default function ChatNode({
  node,
  previous,
  next,
  header,
  summary,
  runs,
  connections,
  onOpenRun,
  onConfirmDraft,
  onCancelDraft,
}: ChatNodeProps) {
  if (node.type === "plan") {
    return <PlanCard entries={node.entries} />;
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
  if (node.type === "channel") {
    if (node.item.kind === "gate" && node.item.gate) {
      return <GateCard gate={node.item.gate} />;
    }
    if (node.item.kind === "system") {
      return <ChannelNotice item={node.item} />;
    }
    return (
      <ChannelCard
        item={node.item}
        currentSessionId={summary.run_id}
        connections={connections}
        runs={runs}
        onConfirmDraft={onConfirmDraft}
        onCancelDraft={onCancelDraft}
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
