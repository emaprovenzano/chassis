import "./EventNode.scss";
import type { RunSummary } from "@/globals/ts/types/ResInterfaces";
import { chunkText } from "@/utils/AcpContentUtils";
import type { TimelineNode } from "@/utils/TimelineUtils";
import ProviderBadge from "@/components/sessions/providerBadge/ProviderBadge";
import { formatClockTime } from "@/services/RunsService";
import { formatThought, thoughtSeconds } from "@/services/EventFlowService";
import Markdown from "@/components/chat/markdown/Markdown";
import i18n from "@/libs/lang/i18n";
import Banner from "@/components/ui/banner/Banner";
import Disclosure from "@/components/ui/disclosure/Disclosure";
import UserBubble from "@/components/chat/userBubble/UserBubble";
import { useTranslation } from "react-i18next";

const NOTICE_VARIANTS = {
  info: "info",
  warning: "warn",
  error: "danger",
} as const;

type EventTimelineNode = Extract<TimelineNode, { type: "event" }>;

interface EventNodeProps {
  node: EventTimelineNode;
  previous: TimelineNode | undefined;
  next: TimelineNode | undefined;
  summary: RunSummary;
  /** First assistant message of a turn: show the author header. */
  header: boolean;
}

function nodeTimestamp(node: TimelineNode | undefined): string | null {
  if (!node) {
    return null;
  }
  if (node.type === "event") {
    return node.event.ts;
  }
  if (node.type === "tool") {
    return node.call.startedAt;
  }
  if (node.type === "channel") {
    return node.item.created_at ?? null;
  }
  return node.ts;
}

function isThoughtNode(node: TimelineNode | undefined): boolean {
  return (
    node?.type === "event" &&
    node.event.update?.sessionUpdate === "agent_thought_chunk"
  );
}

/**
 * Non-tool timeline events shared by chat sessions and worker/terminal runs: user and assistant
 * message chunks (Markdown), a one-line "Thought" note, notices. Thinking is never expandable:
 * while it runs the activity line says so, once the turn moved on a muted "Thought for Ns" stays
 * in the recap.
 */
export default function EventNode({
  node,
  previous,
  next,
  summary,
  header,
}: EventNodeProps) {
  const { t } = useTranslation("chat");
  const event = node.event;
  const update = event.update;
  if (!update) {
    return null;
  }

  if (update.sessionUpdate === "user_message_chunk") {
    const text = chunkText(update) ?? "";
    const attachments = update.attachments ?? [];
    if (!text && attachments.length === 0) {
      return null;
    }
    return (
      <UserBubble attachments={attachments} sessionId={summary.run_id}>
        {text || null}
      </UserBubble>
    );
  }

  if (update.sessionUpdate === "agent_message_chunk") {
    const text = chunkText(update);
    if (!text) {
      return null;
    }
    const time = formatClockTime(event.ts);
    return (
      <div className="msg-a">
        {header && (
          <div className="who">
            <ProviderBadge
              connection={summary.connection}
              harness={summary.harness}
              model={summary.model}
            />
            {time && <span>· {time}</span>}
          </div>
        )}
        <Markdown text={text} />
      </div>
    );
  }

  if (update.sessionUpdate === "agent_thought_chunk") {
    if (!next || isThoughtNode(previous)) {
      return null;
    }
    return (
      <div className="thought">
        {formatThought(thoughtSeconds(event, nodeTimestamp(next)))}
      </div>
    );
  }

  if (update.sessionUpdate === "notice") {
    // A known code has its own translated title and body; the raw text stays behind "Details".
    const known = update.code
      ? i18n.exists(`chat:notice.${update.code}.title`)
      : false;
    const params = {
      path: update.path ?? "",
      roots: new Intl.ListFormat(i18n.language, { type: "conjunction" }).format(
        update.roots ?? []
      ),
    };
    const body = known ? t(`notice.${update.code}.body`, params) : null;
    return (
      <Banner
        className="event-notice"
        variant={NOTICE_VARIANTS[update.severity]}
        role="status"
        title={known ? t(`notice.${update.code}.title`, params) : update.title}
      >
        {body ?? update.description}
        {body && update.description ? (
          <Disclosure
            className="event-notice__details"
            summary={t("eventNode.details")}
          >
            <pre>{update.description}</pre>
          </Disclosure>
        ) : null}
      </Banner>
    );
  }

  return null;
}
