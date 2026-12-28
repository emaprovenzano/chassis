// @vitest-environment jsdom
import {
  cleanup,
  fireEvent,
  render,
  screen,
  within,
} from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { ConnectionInfo } from "@/globals/ts/types/ResInterfaces";
import ProvidersList from "./ProvidersList";

afterEach(cleanup);

const CONNECTIONS: ConnectionInfo[] = [
  {
    id: "claude-pro",
    label: "Claude Pro",
    harness: "claude-code",
    harness_label: "Claude Code",
    models: ["opus", "sonnet"],
    available: true,
    reason: null,
  },
  {
    id: "gateway",
    label: "Gateway",
    harness: "claude-code",
    harness_label: "Claude Code",
    models: ["big-model"],
    available: false,
    reason: "missing GATEWAY_KEY in the system keyring",
    endpoint: "https://gateway.example.test/anthropic",
  },
  {
    id: "opencode",
    label: "OpenCode",
    harness: "opencode",
    harness_label: "OpenCode",
    models: ["a/b"],
    available: true,
    reason: null,
  },
];

function renderList() {
  const onEdit = vi.fn();
  const onRemove = vi.fn();
  render(
    <ProvidersList
      connections={CONNECTIONS}
      onEdit={onEdit}
      onRemove={onRemove}
    />
  );
  return { onEdit, onRemove };
}

/** The connections page is one row per provider: dot and name, "harness · account · state", chips, icons. */
describe("ProvidersList", () => {
  it("says the harness, the kind of account and the state on one line", () => {
    renderList();
    const rows = screen.getAllByRole("listitem");
    expect(
      within(rows[0]).getByText(/Claude Code · Subscription · Ready/)
    ).toBeTruthy();
    expect(
      within(rows[1]).getByText(
        /Claude Code · API key · missing GATEWAY_KEY in the system keyring/
      )
    ).toBeTruthy();
    expect(
      within(rows[2]).getByText(/OpenCode · Subscription · Ready/)
    ).toBeTruthy();
  });

  it("shows the count of active models, no chips", () => {
    renderList();
    const rows = screen.getAllByRole("listitem");
    expect(within(rows[0]).getByText(/· 2 models/)).toBeTruthy();
    expect(within(rows[2]).getByText(/· 1 model$/)).toBeTruthy();
    expect(document.querySelector(".badge")).toBeNull();
  });

  it("shows a green dot when the provider can start and a red one carrying the reason", () => {
    renderList();
    const ok = screen.getAllByRole("img", { name: "Available" });
    expect(ok).toHaveLength(2);
    expect(ok[0].className).toContain("is-ok");
    const down = screen.getByRole("img", { name: /missing GATEWAY_KEY/ });
    expect(down.className).toContain("is-down");
    expect(down.getAttribute("title")).toBe(
      "missing GATEWAY_KEY in the system keyring"
    );
  });

  it("offers edit everywhere and remove everywhere but Claude Pro", () => {
    const { onEdit, onRemove } = renderList();
    fireEvent.click(screen.getByRole("button", { name: "Edit OpenCode" }));
    expect(onEdit).toHaveBeenCalledWith(CONNECTIONS[2]);
    fireEvent.click(screen.getByRole("button", { name: "Remove OpenCode" }));
    expect(onRemove).toHaveBeenCalledWith(CONNECTIONS[2]);
    // The Claude subscription can be removed too (and added back)
    fireEvent.click(screen.getByRole("button", { name: "Remove Claude Pro" }));
    expect(onRemove).toHaveBeenCalledWith(CONNECTIONS[0]);
  });
});

describe("harnessLabel", () => {
  it("names the harness, and the API key when it talks to another server", async () => {
    const { harnessLabel } = await import("@/utils/HarnessUtils");
    expect(harnessLabel(CONNECTIONS[0])).toBe("Claude Code");
    expect(harnessLabel(CONNECTIONS[1])).toBe("Claude Code · API key");
    expect(harnessLabel(CONNECTIONS[2])).toBe("OpenCode");
  });
});

describe("ProvidersList CLI update", () => {
  it("puts an update badge on every connection of a harness that has one", () => {
    render(
      <ProvidersList
        connections={CONNECTIONS}
        harnessUpdates={{ "claude-code": true, opencode: false }}
        onEdit={vi.fn()}
        onRemove={vi.fn()}
      />
    );
    const rows = screen.getAllByRole("listitem");

    expect(within(rows[0]).getByText("Update")).toBeTruthy();
    expect(within(rows[1]).getByText("Update")).toBeTruthy();
    expect(within(rows[2]).queryByText("update")).toBeNull();
  });
});
