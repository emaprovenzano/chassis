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
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type {
  Channel,
  ChannelMessage,
  RunSummary,
} from "@/globals/ts/types/ResInterfaces";
import {
  closeChannel,
  dropChannelMessage,
  editChannelMessage,
  listChannelMessages,
  pauseChannel,
  resumeChannel,
  sendMessageNow,
} from "@/services/ChannelsService";
import { makeRun } from "@/testing/runs";
import ChannelsModal from "./ChannelsModal";

vi.mock("@/services/ChannelsService", () => ({
  listChannelMessages: vi.fn(),
  pauseChannel: vi.fn(async () => ({}) as Channel),
  resumeChannel: vi.fn(async () => ({}) as Channel),
  closeChannel: vi.fn(async () => ({}) as Channel),
  sendMessageNow: vi.fn(async () => ({ id: 1, status: "delivered" })),
  editChannelMessage: vi.fn(async () => ({ id: 1, status: "pending" })),
  dropChannelMessage: vi.fn(async () => ({ id: 1, status: "dropped" })),
}));

function channel(id: string, overrides: Partial<Channel> = {}): Channel {
  return {
    id,
    status: "open",
    members: [
      {
        id: "S-1",
        title: "Lead A",
        kind: "reasoning",
        project: null,
        project_name: null,
      },
      {
        id: "S-2",
        title: "Lead B",
        kind: "reasoning",
        project: null,
        project_name: null,
      },
    ],
    pending: 0,
    auto_messages: 0,
    loop_limit: 20,
    opened_by: "S-1",
    created_at: "2026-12-01T10:00:00Z",
    updated_at: "2026-12-01T10:00:00Z",
    last_message_at: null,
    ...overrides,
  };
}

function message(
  id: number,
  text: string,
  overrides: Partial<ChannelMessage> = {}
): ChannelMessage {
  return {
    id,
    kind: "message",
    from: "S-1",
    from_title: "Lead A",
    text,
    status: "delivered",
    created_at: "2026-12-01T10:00:00Z",
    delivered_at: "2026-12-01T10:00:00Z",
    ...overrides,
  };
}

const RUN = makeRun({
  run_id: "S-1",
  task: "Lead A",
  kind: "session",
  connection: "claude-pro",
  model: "opus",
  cwd: "/workspace",
  status: "idle",
  started_at: "2026-12-01T10:00:00Z",
  repo: null,
  branch: null,
  pid: null,
  ended_at: null,
  parent: null,
  effective_status: "idle",
  elapsed_s: 0,
  now: null,
  cost_usd: null,
  num_turns: null,
});

const RUNS: RunSummary[] = [RUN];

function setup(overrides: {
  channels?: Channel[];
  projectChannels?: Channel[];
  runs?: RunSummary[];
}) {
  const onRefreshChannels = vi.fn(async () => undefined);
  const onOpenRun = vi.fn();
  const onClose = vi.fn();
  const view = render(
    <ChannelsModal
      channels={overrides.channels ?? []}
      projectChannels={overrides.projectChannels ?? []}
      runs={overrides.runs ?? RUNS}
      onRefreshChannels={onRefreshChannels}
      onOpenRun={onOpenRun}
      onClose={onClose}
    />
  );
  return { ...view, onRefreshChannels, onOpenRun, onClose };
}

beforeEach(() => {
  vi.mocked(listChannelMessages).mockReset().mockResolvedValue([]);
  vi.mocked(pauseChannel).mockClear().mockResolvedValue(channel("x"));
  vi.mocked(resumeChannel).mockClear().mockResolvedValue(channel("x"));
  vi.mocked(closeChannel).mockClear().mockResolvedValue(channel("x"));
  vi.mocked(sendMessageNow)
    .mockClear()
    .mockResolvedValue({ id: 1, status: "delivered" });
  vi.mocked(editChannelMessage)
    .mockClear()
    .mockResolvedValue({ id: 1, status: "pending" });
  vi.mocked(dropChannelMessage)
    .mockClear()
    .mockResolvedValue({ id: 1, status: "dropped" });
});

afterEach(cleanup);

describe("ChannelsModal", () => {
  it("lists this project and other projects, paused first then newest, and hides an empty group", async () => {
    const thisProject = [
      channel("ch-open-old", {
        last_message_at: "2026-12-01T10:00:00Z",
        members: [
          {
            id: "S-1",
            title: "Alpha",
            kind: "reasoning",
            project: null,
            project_name: null,
          },
          {
            id: "S-2",
            title: "Beta",
            kind: "reasoning",
            project: null,
            project_name: null,
          },
        ],
      }),
      channel("ch-paused", {
        status: "paused",
        pending: 2,
        last_message_at: "2026-11-01T10:00:00Z",
        members: [
          {
            id: "S-1",
            title: "Opener",
            kind: "reasoning",
            project: null,
            project_name: null,
          },
          {
            id: "S-2",
            title: "Second",
            kind: "reasoning",
            project: null,
            project_name: null,
          },
        ],
        opened_by: "S-2",
      }),
      channel("ch-open-new", {
        last_message_at: "2026-12-02T10:00:00Z",
        members: [
          {
            id: "S-1",
            title: "Gamma",
            kind: "reasoning",
            project: null,
            project_name: null,
          },
          {
            id: "S-2",
            title: "Delta",
            kind: "reasoning",
            project: null,
            project_name: null,
          },
        ],
      }),
      channel("ch-closed", {
        status: "closed",
        last_message_at: "2026-12-03T10:00:00Z",
        members: [
          {
            id: "S-1",
            title: "Epsilon",
            kind: "reasoning",
            project: null,
            project_name: null,
          },
          {
            id: "S-2",
            title: "Zeta",
            kind: "reasoning",
            project: null,
            project_name: null,
          },
        ],
      }),
    ];
    const other = [
      channel("cx-1", {
        status: "paused",
        opened_by: "S-1",
        members: [
          {
            id: "S-1",
            title: "Lead A",
            kind: "reasoning",
            project: "a",
            project_name: "acme",
          },
          {
            id: "S-2",
            title: "Lead B",
            kind: "reasoning",
            project: "b",
            project_name: "petclinic",
          },
        ],
      }),
    ];

    setup({
      channels: thisProject,
      projectChannels: other,
    });

    expect(screen.getByText("This project")).toBeTruthy();
    expect(screen.getByText("Other projects")).toBeTruthy();
    const items = Array.from(
      document.querySelectorAll<HTMLButtonElement>(".chan-nav__item")
    );
    expect(
      items.map((item) => item.querySelector(".chan-nav__line1")?.textContent)
    ).toEqual([
      "Lead → Lead: Opener",
      "Lead → Lead: Delta",
      "Lead → Lead: Beta",
      "Lead → Lead: Zeta",
      "Lead · acme → Lead · petclinic: Lead B",
    ]);
    expect(items[0].getAttribute("aria-current")).toBe("page");
    expect(items[0].getAttribute("title")).toBe("Lead → Lead: Opener");
    expect(items[0].textContent).toContain("Paused");
    expect(items[0].textContent).toContain("2 queued");
    await waitFor(() =>
      expect(listChannelMessages).toHaveBeenCalledWith("ch-paused", undefined)
    );
  });

  it("lists only this project when there are no channels with other projects", async () => {
    setup({ channels: [channel("ch-1")] });
    expect(screen.getByText("This project")).toBeTruthy();
    expect(screen.queryByText("Other projects")).toBeNull();
  });

  it("calls Pause, Resume and Close with the channel's scope, and Close only after the confirm", async () => {
    const open = channel("cx-open", {
      opened_by: "S-1",
      members: [
        {
          id: "S-1",
          title: "Lead A",
          kind: "reasoning",
          project: "a",
          project_name: "acme",
        },
        {
          id: "S-2",
          title: "Lead B",
          kind: "reasoning",
          project: "b",
          project_name: "petclinic",
        },
      ],
    });
    const { rerender, onRefreshChannels } = setup({
      projectChannels: [open],
    });
    await waitFor(() =>
      expect(listChannelMessages).toHaveBeenCalledWith("cx-open", "projects")
    );

    fireEvent.click(screen.getByRole("button", { name: "Pause" }));
    await waitFor(() =>
      expect(pauseChannel).toHaveBeenCalledWith("cx-open", "projects")
    );
    await waitFor(() => expect(onRefreshChannels).toHaveBeenCalled());

    const paused = { ...open, status: "paused" as const };
    rerender(
      <ChannelsModal
        channels={[]}
        projectChannels={[paused]}
        runs={RUNS}
        onRefreshChannels={onRefreshChannels}
        onOpenRun={vi.fn()}
        onClose={vi.fn()}
      />
    );
    expect(
      screen.getByText("Paused: no message is delivered until you resume it.")
    ).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Resume" }));
    await waitFor(() =>
      expect(resumeChannel).toHaveBeenCalledWith("cx-open", "projects")
    );

    const bar = document.querySelector(".channels-bar") as HTMLElement;
    fireEvent.click(within(bar).getByRole("button", { name: "Close" }));
    expect(closeChannel).not.toHaveBeenCalled();
    const dialog = screen.getByRole("alertdialog");
    expect(within(dialog).getByText("Close this channel?")).toBeTruthy();
    expect(
      within(dialog).getByText("Messages still waiting are dropped.")
    ).toBeTruthy();
    fireEvent.click(within(dialog).getByRole("button", { name: "Close" }));
    await waitFor(() =>
      expect(closeChannel).toHaveBeenCalledWith(
        "cx-open",
        undefined,
        "projects"
      )
    );
  });

  it("shows the ratio of an open channel and the member of another project as plain text", async () => {
    const open = channel("cx-open", {
      auto_messages: 3,
      loop_limit: 20,
      opened_by: "S-1",
      members: [
        {
          id: "S-1",
          title: "Lead A",
          kind: "reasoning",
          project: "a",
          project_name: "acme",
        },
        {
          id: "S-2",
          title: "Lead B",
          kind: "reasoning",
          project: "b",
          project_name: "petclinic",
        },
      ],
    });
    setup({ projectChannels: [open] });
    const ratio = screen.getByText("3/20");
    expect(ratio.getAttribute("title")).toBe("Messages without a user action");
    expect(
      screen.getByRole("button", { name: "Lead · acme: Lead A · opus" })
    ).toBeTruthy();
    expect(
      screen.queryByRole("button", { name: "Lead · petclinic: Lead B" })
    ).toBeNull();
    expect(screen.getByText("Lead · petclinic: Lead B")).toBeTruthy();
    const bar = document.querySelector(".channels-bar") as HTMLElement;
    const status = bar.querySelector(".channels-bar__status") as HTMLElement;
    expect(status.textContent).toContain("Open");
    expect(status.textContent).toContain("3/20");
    const acts = bar.querySelector(".channels-bar__acts") as HTMLElement;
    expect(within(acts).getByRole("button", { name: "Pause" })).toBeTruthy();
    expect(within(acts).getByRole("button", { name: "Close" })).toBeTruthy();
  });

  it("ignores a late answer for the channel the user already left", async () => {
    const first = channel("ch-a", {
      last_message_at: "2026-12-02T10:00:00Z",
      members: [
        {
          id: "S-1",
          title: "Alpha",
          kind: "reasoning",
          project: null,
          project_name: null,
        },
        {
          id: "S-2",
          title: "Beta",
          kind: "reasoning",
          project: null,
          project_name: null,
        },
      ],
    });
    const second = channel("ch-b", {
      last_message_at: "2026-12-01T10:00:00Z",
      members: [
        {
          id: "S-1",
          title: "Gamma",
          kind: "reasoning",
          project: null,
          project_name: null,
        },
        {
          id: "S-2",
          title: "Delta",
          kind: "reasoning",
          project: null,
          project_name: null,
        },
      ],
    });
    let releaseFirst: (messages: ChannelMessage[]) => void = () => undefined;
    vi.mocked(listChannelMessages).mockImplementation((id) => {
      if (id === "ch-a") {
        return new Promise<ChannelMessage[]>((resolve) => {
          releaseFirst = resolve;
        });
      }
      return Promise.resolve([message(2, "from the second")]);
    });

    setup({ channels: [first, second] });
    await waitFor(() =>
      expect(listChannelMessages).toHaveBeenCalledWith("ch-a", undefined)
    );
    const items =
      document.querySelectorAll<HTMLButtonElement>(".chan-nav__item");
    fireEvent.click(items[1]);
    await waitFor(() =>
      expect(screen.getByText("from the second")).toBeTruthy()
    );

    await act(async () => {
      releaseFirst([message(1, "too late")]);
    });

    expect(screen.queryByText("too late")).toBeNull();
    expect(screen.getByText("from the second")).toBeTruthy();
  });

  it("shows one header, no navigation and no Back when there are no channels", async () => {
    setup({});
    expect(
      screen.getByText("No conversations between sessions yet.")
    ).toBeTruthy();
    expect(screen.queryByText("This project")).toBeNull();
    expect(screen.queryByText("Other projects")).toBeNull();
    const shell = screen.getByRole("dialog", { name: "Channels" });
    expect(shell.classList.contains("channels-modal--empty")).toBe(true);
    expect(shell.getAttribute("data-view")).toBe("detail");
    const headers = shell.querySelectorAll(".modal-header");
    expect(headers).toHaveLength(1);
    expect(headers[0].querySelector(".modal-header__title")?.textContent).toBe(
      "Channels"
    );
    expect(within(shell).queryByRole("navigation")).toBeNull();
    expect(within(shell).queryByRole("button", { name: "Back" })).toBeNull();
    expect(headers[0].querySelector(".modal-header__close")).toBeTruthy();
    expect(listChannelMessages).not.toHaveBeenCalled();
  });

  it("shows the navigation and two columns when there is a channel", async () => {
    setup({ channels: [channel("ch-1")] });
    const shell = screen.getByRole("dialog", { name: "Channels" });
    expect(shell.classList.contains("channels-modal--empty")).toBe(false);
    expect(shell.getAttribute("data-view")).toBe("list");
    expect(within(shell).getByRole("navigation")).toBeTruthy();
    expect(shell.querySelectorAll(".modal-header")).toHaveLength(2);
    expect(within(shell).getByRole("button", { name: "Back" })).toBeTruthy();
  });

  it("goes from one column to two when a channel arrives while the window is open", async () => {
    const { rerender, onRefreshChannels } = setup({});
    expect(
      within(screen.getByRole("dialog", { name: "Channels" })).queryByRole(
        "navigation"
      )
    ).toBeNull();
    rerender(
      <ChannelsModal
        channels={[channel("ch-1")]}
        projectChannels={[]}
        runs={RUNS}
        onRefreshChannels={onRefreshChannels}
        onOpenRun={vi.fn()}
        onClose={vi.fn()}
      />
    );
    const shell = screen.getByRole("dialog", { name: "Channels" });
    expect(shell.classList.contains("channels-modal--empty")).toBe(false);
    expect(within(shell).getByRole("navigation")).toBeTruthy();
    expect(shell.querySelectorAll(".modal-header")).toHaveLength(2);
  });

  it("boxes the messages and aligns the opener left and the other member right", async () => {
    const ch = channel("ch-1", {
      members: [
        {
          id: "S-1",
          title: "Lead A",
          kind: "reasoning",
          project: null,
          project_name: null,
        },
        {
          id: "S-2",
          title: "S-00001 — Item search",
          kind: "worker",
          project: null,
          project_name: null,
        },
      ],
    });
    vi.mocked(listChannelMessages).mockResolvedValue([
      message(1, "from the opener", {
        from: "S-1",
        from_title: "Lead A",
      }),
      message(2, "from the worker", {
        from: "S-2",
        from_title: "S-00001 — Item search",
      }),
    ]);
    setup({ channels: [ch] });

    expect(await screen.findByText("from the opener")).toBeTruthy();
    const boxes = Array.from(
      document.querySelectorAll<HTMLElement>(".channels-msg")
    );
    expect(boxes).toHaveLength(2);
    expect(boxes[0].classList.contains("is-opener")).toBe(true);
    expect(boxes[1].classList.contains("is-other")).toBe(true);
    expect(boxes[0].textContent).toContain("Lead: Lead A");
    expect(boxes[1].textContent).toContain("Worker: S-00001 — Item search");
  });

  it("sends a queued message now from the Channels window", async () => {
    const ch = channel("ch-1");
    vi.mocked(listChannelMessages).mockResolvedValue([
      message(4, "queued", { status: "pending" }),
    ]);
    setup({ channels: [ch] });
    const sendNow = await screen.findByRole("button", { name: "Send now" });

    fireEvent.click(sendNow);
    await waitFor(() =>
      expect(sendMessageNow).toHaveBeenCalledWith(4, undefined)
    );
  });

  it("edits a queued message in a textarea inside the Channels window", async () => {
    const ch = channel("ch-1");
    vi.mocked(listChannelMessages).mockResolvedValue([
      message(5, "before", { status: "pending" }),
    ]);
    setup({ channels: [ch] });

    fireEvent.click(await screen.findByRole("button", { name: "Edit" }));
    fireEvent.change(screen.getByLabelText("Message"), {
      target: { value: "after" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() =>
      expect(editChannelMessage).toHaveBeenCalledWith(5, "after", undefined)
    );
  });

  it("drops a queued message from the Channels window", async () => {
    const ch = channel("ch-1");
    vi.mocked(listChannelMessages).mockResolvedValue([
      message(6, "to drop", { status: "pending" }),
    ]);
    setup({ channels: [ch] });

    fireEvent.click(await screen.findByRole("button", { name: "Drop" }));
    await waitFor(() =>
      expect(dropChannelMessage).toHaveBeenCalledWith(6, undefined)
    );
  });

  it("renders a system message as a notice, with no box and no buttons", async () => {
    const ch = channel("ch-1");
    vi.mocked(listChannelMessages).mockResolvedValue([
      message(7, "worker stopped without a report", {
        kind: "system",
        from: "S-2",
        from_title: "S-00001 — Item search",
        status: "pending",
      }),
    ]);
    setup({ channels: [ch] });

    expect(
      await screen.findByText("worker stopped without a report")
    ).toBeTruthy();
    const notice = document.querySelector(".chan-notice") as HTMLElement;
    expect(notice).toBeTruthy();
    expect(notice.textContent).toContain("Queued");
    const list = document.querySelector(".channels-messages") as HTMLElement;
    expect(within(list).queryByRole("button")).toBeNull();
  });
});
