import {
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
  type KeyboardEvent,
  type RefObject,
} from "react";
import type { AgentCommand } from "@/globals/ts/types/DataInterfaces";
import { useComposerSources } from "@/contexts/ComposerSourcesContext";
import {
  applySuggestion,
  detectTrigger,
  matchCommands,
  matchFiles,
} from "@/utils/TriggersUtils";

export interface Suggestion {
  key: string;
  label: string;
  hint: string;
  /** The second line of the row (agent commands): one line, ellipsis. */
  description: string;
  /** The right side of the row: the agent's label. */
  source: string;
  replacement: string;
}

/** What the agent offers at `/`, and the label on the right of its rows. */
export interface AgentCommandsSource {
  commands: AgentCommand[];
  source?: string;
}

function buildSuggestions(
  kind: "/" | "@" | null,
  query: string,
  filePaths: string[],
  agent: AgentCommandsSource
): Suggestion[] {
  if (kind === "/") {
    return matchCommands(agent.commands, query).map((command) => ({
      key: `command:${command.name}`,
      label: `/${command.name}`,
      hint: command.hint ?? "",
      description: command.description,
      source: agent.source ?? "",
      // A command keeps its name and takes arguments: "/review " and the user writes the rest.
      replacement: `/${command.name} `,
    }));
  }
  if (kind === "@") {
    return matchFiles(filePaths, query).map((path) => ({
      key: path,
      label: path,
      hint: "",
      description: "",
      source: "",
      replacement: `@${path} `,
    }));
  }
  return [];
}

export interface ComposerSuggestions {
  suggestions: Suggestion[];
  popupOpen: boolean;
  /** The `/` popup has nothing from the agent: one muted row says so. */
  emptyNotice: boolean;
  activeIndex: number;
  setActiveIndex: (index: number) => void;
  /** Selection moved or text changed: remember the caret and reset the highlighted row. */
  setCaret: (caret: number) => void;
  choose: (suggestion: Suggestion) => void;
  /** Handle ArrowUp/Down, Enter, Tab and Escape while the popup is open; true when consumed. */
  handleKeyDown: (event: KeyboardEvent<HTMLTextAreaElement>) => boolean;
}

/** `/` command and `@` file suggestions for a draft textarea, shared by chat and home. */
export function useComposerSuggestions(
  draft: string,
  setDraft: (text: string) => void,
  textareaRef: RefObject<HTMLTextAreaElement | null>,
  agent: AgentCommandsSource = { commands: [] }
): ComposerSuggestions {
  const [caret, setCaretState] = useState(0);
  const [activeIndex, setActiveIndex] = useState(0);
  const [dismissed, setDismissed] = useState<string | null>(null);
  const pendingCaret = useRef<number | null>(null);
  const { filePaths, loadFiles } = useComposerSources();

  const trigger = detectTrigger(draft, caret);
  const triggerKey = trigger ? `${trigger.kind}:${trigger.start}` : null;
  const triggerKind = trigger?.kind ?? null;
  const triggerQuery = trigger?.query ?? "";
  const suggestions = buildSuggestions(
    triggerKind,
    triggerQuery,
    filePaths,
    agent
  );
  const emptyNotice =
    triggerKind === "/" && triggerQuery === "" && agent.commands.length === 0;
  const popupOpen =
    (suggestions.length > 0 || emptyNotice) && triggerKey !== dismissed;

  // Esc closes the menu for the trigger being typed: deleting it, or another trigger, reopens it.
  /* eslint-disable react-hooks/set-state-in-effect -- the dismissal ends when its trigger is gone */
  useEffect(() => {
    if (dismissed !== null && triggerKey !== dismissed) {
      setDismissed(null);
    }
  }, [triggerKey, dismissed]);
  /* eslint-enable react-hooks/set-state-in-effect */

  // Files are listed at mount, not on the trigger: a list fetched on the first `@`
  // arrived a round trip later.
  useEffect(() => {
    loadFiles();
  }, [loadFiles]);

  useLayoutEffect(() => {
    if (pendingCaret.current !== null && textareaRef.current) {
      textareaRef.current.setSelectionRange(
        pendingCaret.current,
        pendingCaret.current
      );
      pendingCaret.current = null;
    }
  }, [draft, textareaRef]);

  function setCaret(next: number) {
    setCaretState(next);
    setActiveIndex(0);
  }

  function choose(suggestion: Suggestion) {
    if (!trigger) {
      return;
    }
    const applied = applySuggestion(draft, trigger, suggestion.replacement);
    pendingCaret.current = applied.caret;
    setDraft(applied.text);
    setCaretState(applied.caret);
    setActiveIndex(0);
    textareaRef.current?.focus();
  }

  function handleKeyDown(event: KeyboardEvent<HTMLTextAreaElement>): boolean {
    if (!popupOpen || event.nativeEvent.isComposing) {
      return false;
    }
    if (event.key === "Escape") {
      event.preventDefault();
      setDismissed(triggerKey);
      return true;
    }
    if (suggestions.length === 0) {
      // Only the "no agent commands" row: arrows do nothing and Enter sends what was typed.
      return false;
    }
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      const step = event.key === "ArrowDown" ? 1 : suggestions.length - 1;
      setActiveIndex((activeIndex + step) % suggestions.length);
      return true;
    }
    if (event.key === "Enter" || event.key === "Tab") {
      event.preventDefault();
      choose(suggestions[Math.min(activeIndex, suggestions.length - 1)]);
      return true;
    }
    return false;
  }

  return {
    suggestions,
    popupOpen,
    emptyNotice,
    activeIndex,
    setActiveIndex,
    setCaret,
    choose,
    handleKeyDown,
  };
}
