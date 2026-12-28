// @vitest-environment jsdom
import { type KeyboardEvent, useRef, useState } from "react";
import { act, renderHook } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import "@/libs/lang/i18n";
import type { AgentCommand } from "@/globals/ts/types/DataInterfaces";
import { useComposerSuggestions } from "./useComposerSuggestions";

const COMMANDS: AgentCommand[] = [
  { name: "review", description: "Review a change" },
  { name: "compact", description: "Compact the context" },
];

function useHarness() {
  const [draft, setDraft] = useState("");
  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const sug = useComposerSuggestions(draft, setDraft, textareaRef, {
    commands: COMMANDS,
    source: "Claude Code",
  });
  return { draft, setDraft, sug };
}

function escapeKey(): KeyboardEvent<HTMLTextAreaElement> {
  return {
    key: "Escape",
    preventDefault: vi.fn(),
    nativeEvent: { isComposing: false },
  } as unknown as KeyboardEvent<HTMLTextAreaElement>;
}

describe("useComposerSuggestions dismissal", () => {
  it("opens again after Esc once the slash is deleted, and stays closed while its trigger remains", () => {
    const { result } = renderHook(() => useHarness());
    // Typing leaves the caret after the text, as the textarea does.
    const type = (text: string) =>
      act(() => {
        result.current.setDraft(text);
        result.current.sug.setCaret(text.length);
      });

    type("/");
    expect(result.current.sug.popupOpen).toBe(true);

    act(() => {
      result.current.sug.handleKeyDown(escapeKey());
    });
    expect(result.current.sug.popupOpen).toBe(false);

    // Typing more letters keeps the same trigger ("/:0"): still closed.
    type("/re");
    expect(result.current.sug.popupOpen).toBe(false);

    // The slash is deleted and typed again: a new trigger, the menu opens.
    type("");
    type("/");
    expect(result.current.sug.popupOpen).toBe(true);
  });
});
