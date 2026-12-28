// @vitest-environment jsdom
import { createRef } from "react";
import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { useComposerSuggestions } from "@/hooks/useComposerSuggestions";
import ComposerBox from "./ComposerBox";

function suggestions(
  count: number,
  activeIndex: number
): ReturnType<typeof useComposerSuggestions> {
  return {
    suggestions: Array.from({ length: count }, (_, index) => ({
      key: `command:c${index}`,
      label: `/c${index}`,
      hint: "",
      description: "",
      source: "Claude Code",
      replacement: `/c${index} `,
    })),
    popupOpen: true,
    emptyNotice: false,
    activeIndex,
    setActiveIndex: () => undefined,
    setCaret: () => undefined,
    choose: () => undefined,
    handleKeyDown: () => false,
  };
}

describe("ComposerBox suggestions", () => {
  it("lists every command and keeps the highlighted row in view", () => {
    const scrollIntoView = vi.fn();
    Object.defineProperty(Element.prototype, "scrollIntoView", {
      value: scrollIntoView,
      configurable: true,
    });

    render(
      <ComposerBox
        draft="/"
        onDraft={() => undefined}
        sug={suggestions(20, 19)}
        textareaRef={createRef<HTMLTextAreaElement>()}
        placeholder="Message"
        rows={1}
        onKeyDown={() => undefined}
        send={{
          canSend: true,
          onSend: () => undefined,
          label: "Send",
          title: "Send",
        }}
      />
    );

    const rows = screen.getAllByRole("option");
    expect(rows).toHaveLength(20);
    expect(scrollIntoView).toHaveBeenCalledTimes(1);
    // The last row (ArrowDown wraps to it) is the one the list scrolls to.
    expect(scrollIntoView.mock.instances[0]).toBe(rows[19]);
  });
});
