// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { ModelLabelsProvider } from "@/contexts/ModelLabelsContext";
import ProviderBadge from "./ProviderBadge";
import {
  DEFAULT_CONNECTION_COLORS,
  ConnectionColorsProvider,
} from "@/contexts/ConnectionColorsContext";
import { connectionColor } from "@/utils/ConnectionColorsUtils";

afterEach(() => {
  cleanup();
});

describe("connectionColor", () => {
  it("uses the connection's color, else its harness's, else none", () => {
    const colors = DEFAULT_CONNECTION_COLORS;
    expect(connectionColor(colors, "claude-pro", "claude-code")).toBe(
      "#d49a68"
    );
    // another connection of the same harness shares the harness color
    expect(connectionColor(colors, "claude-work", "claude-code")).toBe(
      "#d49a68"
    );
    expect(connectionColor(colors, "deepseek", "claude-code")).toBe("#6f94f2");
    expect(connectionColor(colors, "claude-pro")).toBeNull();
    expect(connectionColor(colors, "unknown", "opencode")).toBeNull();
    expect(connectionColor(colors, null)).toBeNull();
  });

  it("honours the colors saved by the user, per connection or per harness", () => {
    const own = { ...DEFAULT_CONNECTION_COLORS, "claude-pro": "#123456" };
    expect(connectionColor(own, "claude-pro", "claude-code")).toBe("#123456");
    expect(connectionColor(own, "claude-work", "claude-code")).toBe("#d49a68");
    const byHarness = { "claude-code": "#abcdef" };
    expect(connectionColor(byHarness, "claude-work", "claude-code")).toBe(
      "#abcdef"
    );
  });
});

describe("ProviderBadge", () => {
  it("shows the model name with the provider color", () => {
    render(
      <ConnectionColorsProvider
        value={{ ...DEFAULT_CONNECTION_COLORS, "claude-pro": "#abcdef" }}
      >
        <ProviderBadge connection="claude-pro" model="opus" />
      </ConnectionColorsProvider>
    );
    const badge = screen.getByText("opus");
    expect(badge.className).toContain("badge--colored");
    expect(badge.style.getPropertyValue("--c")).toBe("#abcdef");
    expect(badge.getAttribute("title")).toBe("claude-pro · opus");
  });

  it("falls back to the provider and a neutral badge", () => {
    render(<ProviderBadge connection="someone" model={null} />);
    const badge = screen.getByText("someone");
    expect(badge.className).not.toContain("badge--colored");
    expect(badge.style.getPropertyValue("--c")).toBe("");
  });

  it("shows the provider's own name for the model, the id stays in the tooltip", () => {
    render(
      <ModelLabelsProvider
        value={{ "claude-pro": { "claude-haiku-5-5": "Haiku 5.5" } }}
      >
        <ProviderBadge connection="claude-pro" model="claude-haiku-5-5" />
      </ModelLabelsProvider>
    );

    const badge = screen.getByText("Haiku 5.5");
    expect(badge.getAttribute("title")).toBe("claude-pro · claude-haiku-5-5");
  });
});
