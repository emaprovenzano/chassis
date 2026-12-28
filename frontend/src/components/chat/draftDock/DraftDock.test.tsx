// @vitest-environment jsdom
import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { ChannelEvent } from "@/globals/ts/types/DataInterfaces";
import type { ConnectionInfo } from "@/globals/ts/types/ResInterfaces";
import { pickOption, selectText } from "@/testing/select";
import DraftDock from "./DraftDock";

vi.mock("@/api/ChannelsApi", () => ({
  listChannelTargets: vi.fn(async () => [
    {
      id: "S-2",
      title: "Builder",
      kind: "worker",
      connection: "claude-pro",
      model: "sonnet",
      busy: false,
    },
  ]),
  fetchGateOutput: vi.fn(async () => ""),
}));

const CONNECTIONS: ConnectionInfo[] = [
  {
    id: "claude-pro",
    label: "Claude Pro",
    harness: "claude-code",
    harness_label: "Claude Code",
    models: ["sonnet", "opus"],
    default_model: "sonnet",
    available: true,
    reason: null,
  },
];

function draft(
  id: string,
  overrides: Partial<ChannelEvent> = {}
): ChannelEvent {
  return {
    kind: "draft",
    draft_id: id,
    message_id: 1,
    from: "S-1",
    from_title: "Orchestrator",
    target: { session: "S-2" },
    text: `text ${id}`,
    status: "draft",
    created_at: "2026-12-01T10:00:00Z",
    ...overrides,
  };
}

function handlers() {
  return {
    onConfirmDraft: vi.fn(async () => undefined),
    onCancelDraft: vi.fn(async () => undefined),
    onSendNow: vi.fn(async () => undefined),
    onEditMessage: vi.fn(async () => undefined),
    onDropMessage: vi.fn(async () => undefined),
    onOpenRun: vi.fn(),
  };
}

function dockElement(
  draftsWaiting: ChannelEvent[],
  spies: ReturnType<typeof handlers>
) {
  return (
    <DraftDock
      draftsWaiting={draftsWaiting}
      currentSessionId="S-1"
      connections={CONNECTIONS}
      {...spies}
    />
  );
}

function panels(): HTMLElement[] {
  return Array.from(
    document.querySelectorAll<HTMLElement>(".draft-dock__panel")
  );
}

function visiblePanel(): HTMLElement {
  const panel = document.querySelector<HTMLElement>(
    ".draft-dock__panel:not([hidden])"
  );
  if (!panel) {
    throw new Error("no visible draft panel");
  }
  return panel;
}

afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

describe("DraftDock", () => {
  it("shows one draft without tabs: its name, its title and the 8-row textarea", () => {
    const spies = handlers();
    const one = draft("cd-1", {
      target: {
        new: {
          kind: "worker",
          title: "Item search and export",
          connection: "claude-pro",
          model: "sonnet",
        },
      },
    });
    render(dockElement([one], spies));

    const region = screen.getByRole("region", { name: "Drafts waiting" });
    expect(within(region).queryAllByRole("tab")).toHaveLength(0);
    expect(within(region).queryAllByRole("tabpanel")).toHaveLength(0);
    expect(within(region).getByText("Channel draft")).toBeTruthy();
    const title = region.querySelector(".tcard__ref");
    expect(title?.textContent).toBe("Item search and export");
    expect(title?.getAttribute("title")).toBe("Item search and export");
    const textarea = within(region).getByLabelText("Message");
    expect((textarea as HTMLTextAreaElement).rows).toBe(8);
    expect(within(region).getByRole("button", { name: "Send" })).toBeTruthy();
    expect(within(region).getByRole("button", { name: "Cancel" })).toBeTruthy();
  });

  it("names a draft to another project with its project", () => {
    const spies = handlers();
    const other = draft("cxd-1", {
      scope: "projects",
      target: {
        project: "p",
        project_name: "acme-api",
        session: "S-2",
        title: "Database choice",
      },
    });
    render(dockElement([other], spies));
    expect(screen.getByText("Message to another project")).toBeTruthy();
    expect(document.querySelector(".tcard__ref")?.textContent).toBe(
      "acme-api · Database choice"
    );
  });

  it("shows two drafts as two tabs, one panel at a time, in arrival order", () => {
    const spies = handlers();
    const first = draft("cd-a", { from_title: "Lead A" });
    const second = draft("cd-b", { from_title: "Lead B" });
    render(dockElement([first, second], spies));

    const tabs = screen.getAllByRole("tab");
    expect(tabs.map((tab) => tab.textContent?.trim())).toEqual([
      "Lead A",
      "Lead B",
    ]);
    expect(tabs[0].getAttribute("aria-selected")).toBe("true");
    expect(tabs[1].getAttribute("aria-selected")).toBe("false");
    expect(screen.getByText("2 waiting")).toBeTruthy();

    const all = panels();
    expect(all).toHaveLength(2);
    expect(all[0].getAttribute("role")).toBe("tabpanel");
    expect(all[0].getAttribute("aria-labelledby")).toBe(tabs[0].id);
    expect(all[0].hidden).toBe(false);
    expect(all[1].hidden).toBe(true);
    expect(within(all[0]).getByLabelText("Message")).toHaveProperty(
      "value",
      "text cd-a"
    );
    expect(
      (within(all[1]).getByLabelText("Message") as HTMLTextAreaElement).value
    ).toBe("text cd-b");
  });

  it("keeps the edited text and the changed model through a tab change and from two drafts to one", () => {
    const spies = handlers();
    const first = draft("cd-a", {
      from_title: "Lead A",
      target: {
        new: {
          kind: "worker",
          connection: "claude-pro",
          model: "sonnet",
        },
      },
    });
    const second = draft("cd-b", { from_title: "Lead B" });
    const { rerender } = render(dockElement([first, second], spies));

    const textarea = within(visiblePanel()).getByLabelText("Message");
    fireEvent.change(textarea, { target: { value: "edited A" } });
    pickOption("Model", "opus");
    expect(selectText("Model")).toBe("opus");

    fireEvent.click(screen.getAllByRole("tab")[1]);
    expect(visiblePanel()).toBe(panels()[1]);
    expect(within(visiblePanel()).getByLabelText("Message")).toHaveProperty(
      "value",
      "text cd-b"
    );

    fireEvent.click(screen.getAllByRole("tab")[0]);
    expect(within(visiblePanel()).getByLabelText("Message")).toHaveProperty(
      "value",
      "edited A"
    );
    expect(selectText("Model")).toBe("opus");

    rerender(dockElement([first], spies));
    expect(screen.queryAllByRole("tab")).toHaveLength(0);
    expect(within(visiblePanel()).getByLabelText("Message")).toHaveProperty(
      "value",
      "edited A"
    );
    expect(selectText("Model")).toBe("opus");
    expect(document.querySelector(".tcard__ref")?.textContent).toBe("Lead A");
  });

  it("after Send selects the next tab, locks its buttons for 500 ms and never focuses Send", async () => {
    vi.useFakeTimers();
    const spies = handlers();
    const first = draft("cd-a", { from_title: "Lead A" });
    const second = draft("cd-b", { from_title: "Lead B" });
    const third = draft("cd-c", { from_title: "Lead C" });
    const { rerender } = render(dockElement([first, second, third], spies));

    const send = within(visiblePanel()).getByRole("button", { name: "Send" });
    send.focus();
    fireEvent.click(send);
    await act(async () => {
      await Promise.resolve();
    });
    expect(spies.onConfirmDraft).toHaveBeenCalledWith(
      "cd-a",
      { session: "S-2" },
      "text cd-a"
    );

    rerender(dockElement([second, third], spies));
    const tabs = screen.getAllByRole("tab");
    expect(tabs[0].textContent?.trim()).toBe("Lead B");
    expect(tabs[0].getAttribute("aria-selected")).toBe("true");
    expect(document.activeElement).toBe(tabs[0]);

    const sendNext = within(visiblePanel()).getByRole("button", {
      name: "Send",
    }) as HTMLButtonElement;
    const cancelNext = within(visiblePanel()).getByRole("button", {
      name: "Cancel",
    }) as HTMLButtonElement;
    expect(sendNext.disabled).toBe(true);
    expect(cancelNext.disabled).toBe(true);
    fireEvent.click(sendNext);
    await act(async () => {
      await Promise.resolve();
    });
    expect(spies.onConfirmDraft).toHaveBeenCalledTimes(1);

    await act(async () => {
      await vi.advanceTimersByTimeAsync(499);
    });
    expect(sendNext.disabled).toBe(true);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(1);
    });
    expect(sendNext.disabled).toBe(false);
    expect(cancelNext.disabled).toBe(false);
  });

  it("after Cancel selects the previous draft when it is the last and focuses its textarea", async () => {
    vi.useFakeTimers();
    const spies = handlers();
    const first = draft("cd-a", { from_title: "Lead A" });
    const second = draft("cd-b", { from_title: "Lead B" });
    const { rerender } = render(dockElement([first, second], spies));

    const cancel = within(visiblePanel()).getByRole("button", {
      name: "Cancel",
    });
    cancel.focus();
    fireEvent.click(cancel);
    await act(async () => {
      await Promise.resolve();
    });
    expect(spies.onCancelDraft).toHaveBeenCalledWith("cd-a");

    rerender(dockElement([second], spies));
    expect(screen.queryAllByRole("tab")).toHaveLength(0);
    const textarea = within(visiblePanel()).getByLabelText(
      "Message"
    ) as HTMLTextAreaElement;
    expect(document.activeElement).toBe(textarea);
    const send = within(visiblePanel()).getByRole("button", {
      name: "Send",
    }) as HTMLButtonElement;
    const cancelNext = within(visiblePanel()).getByRole("button", {
      name: "Cancel",
    }) as HTMLButtonElement;
    expect(send.disabled).toBe(true);
    expect(cancelNext.disabled).toBe(true);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(500);
    });
    expect(send.disabled).toBe(false);
    expect(cancelNext.disabled).toBe(false);
  });

  it("a new draft adds a tab without moving the selection", () => {
    const spies = handlers();
    const first = draft("cd-a", { from_title: "Lead A" });
    const second = draft("cd-b", { from_title: "Lead B" });
    const third = draft("cd-c", { from_title: "Lead C" });
    const { rerender } = render(dockElement([first, second], spies));

    fireEvent.click(screen.getAllByRole("tab")[1]);
    rerender(dockElement([first, second, third], spies));

    const tabs = screen.getAllByRole("tab");
    expect(tabs).toHaveLength(3);
    expect(tabs[1].getAttribute("aria-selected")).toBe("true");
    expect(visiblePanel()).toBe(panels()[1]);
  });

  it("keeps the tab open with its error above the actions", async () => {
    const spies = handlers();
    spies.onConfirmDraft = vi.fn(async () => {
      throw new Error("boom");
    });
    const first = draft("cd-a", { from_title: "Lead A" });
    const second = draft("cd-b", { from_title: "Lead B" });
    render(dockElement([first, second], spies));

    fireEvent.click(
      within(visiblePanel()).getByRole("button", { name: "Send" })
    );
    await waitFor(() =>
      expect(within(visiblePanel()).getByRole("alert").textContent).toBe("boom")
    );
    expect(screen.getAllByRole("tab")).toHaveLength(2);
    expect(panels()[0].hidden).toBe(false);
    expect(
      within(visiblePanel()).getByRole("button", { name: "Send" })
    ).toBeTruthy();
  });

  it("shows no dock after the last draft leaves", () => {
    const spies = handlers();
    const first = draft("cd-a", { from_title: "Lead A" });
    const { rerender } = render(dockElement([first], spies));
    expect(screen.getByRole("region", { name: "Drafts waiting" })).toBeTruthy();
    rerender(dockElement([], spies));
    expect(screen.queryByRole("region", { name: "Drafts waiting" })).toBeNull();
    expect(document.querySelector(".draft-dock")).toBeNull();
  });
});
