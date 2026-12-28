import StartStages from "@/components/home/startStages/StartStages";
import UserBubble from "@/components/chat/userBubble/UserBubble";
import type { StartStage } from "@/contexts/StartingSessionContext";

interface StartingSessionProps {
  /** The first message, shown while the session starts. */
  text: string;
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
  agent,
  stage,
}: StartingSessionProps) {
  return (
    <>
      <UserBubble>{text}</UserBubble>
      <StartStages agent={agent} stage={stage} />
    </>
  );
}
