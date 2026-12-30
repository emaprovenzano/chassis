import StartStages from "@/components/home/startStages/StartStages";
import UserBubble from "@/components/chat/userBubble/UserBubble";
import type { StartStage } from "@/contexts/StartingSessionContext";
import type { AttachmentInfo } from "@/globals/ts/types/DataInterfaces";

interface StartingSessionProps {
  /** The first message, shown while the session starts. */
  text: string;
  /** The files of the first message, shown as cards under the text. */
  attachments?: AttachmentInfo[];
  agent: string;
  stage: StartStage;
}

/**
 * The content of a new session's thread before the chat: the first message in the
 * chat's own bubble, then the start stages. The page around it (header, thread, card) is the
 * chat's own, so the switch to the session moves nothing.
 */
export default function StartingSession({
  text,
  attachments = [],
  agent,
  stage,
}: StartingSessionProps) {
  return (
    <>
      <UserBubble attachments={attachments}>{text || null}</UserBubble>
      <StartStages agent={agent} stage={stage} />
    </>
  );
}
