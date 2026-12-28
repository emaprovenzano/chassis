import { createContext, useContext, type ReactNode } from "react";

/** What the session card can ask of the conversation beside it. */
export interface RevealToolActions {
  /** Open a subagent in the panel beside the chat. */
  openSubagent: (toolCallId: string) => void;
  /** The chat can open the panel: a card outside one offers no such button. */
  canOpenSubagent: boolean;
}

const noop: RevealToolActions = {
  openSubagent: () => undefined,
  canOpenSubagent: false,
};

const RevealToolContext = createContext<RevealToolActions>(noop);

export function RevealToolProvider({
  actions,
  children,
}: {
  actions: RevealToolActions;
  children: ReactNode;
}) {
  return (
    <RevealToolContext.Provider value={actions}>
      {children}
    </RevealToolContext.Provider>
  );
}

/** The chat's answer to the card's click; a card outside a chat gets a no-op. */
export function useRevealTool(): RevealToolActions {
  return useContext(RevealToolContext);
}
