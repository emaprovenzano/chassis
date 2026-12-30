import { createContext, useContext } from "react";
import type { AttachmentInfo } from "@/globals/ts/types/DataInterfaces";

/** How far the start of a session got. */
export type StartStage = "agent" | "waiting";

export interface StartingSessionState {
  /** The run, once the server has created it (``null`` while the agent starts). */
  runId: string | null;
  /** The first message, shown while the session starts. */
  text: string;
  /** The files of the first message, shown as cards under the text. */
  attachments?: AttachmentInfo[];
  /** The agent's name, from the connection the session starts on. */
  agent: string;
  /** That connection's id: the footer shows its usage at once. */
  connection: string;
  stage: StartStage;
  /**
   * The session page has taken over from the starting page. The state stays with the run's text
   * until the chat shows it, so nothing goes empty in between.
   */
  done?: boolean;
}

const StartingSessionContext = createContext<StartingSessionState | null>(null);

export const StartingSessionProvider = StartingSessionContext.Provider;

/** The session being started, or ``null``; the chat, the sidebar row and the home read it. */
export function useStartingSession(): StartingSessionState | null {
  return useContext(StartingSessionContext);
}
