// @vitest-environment jsdom
import { useState } from "react";
import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
} from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { makeRun } from "@/testing/runs";
import { HOME_LOCATION, type UiLocation } from "@/utils/UrlStateUtils";
import { announceHarnessUpdates } from "@/services/HarnessUpdatesService";
import WorkbenchPage from "./WorkbenchPage";

const state = vi.hoisted(() => ({
  run: null as unknown,
  runs: [] as unknown[],
  openRun: vi.fn(),
  go: vi.fn(),
}));

vi.mock("@/hooks/useAppNavigation", () => ({
  useAppNavigation: () => ({
    go: state.go,
    pane: "main",
    setPane: vi.fn(),
    openViewer: vi.fn(),
    closeViewer: vi.fn(),
    openRun: state.openRun,
    openOrchestrator: vi.fn(),
    openSubShell: vi.fn(),
  }),
}));
vi.mock("@/hooks/useProjects", () => ({
  useProjects: () => ({
    totalNeedsYou: 0,
    userProposals: 0,
    projects: [],
    live: false,
    refresh: vi.fn(),
  }),
}));
vi.mock("@/hooks/useProjectInfo", () => ({
  useProjectInfo: () => ({
    projectName: "demo",
    projectLayout: null,
    rootName: "demo",
    projectRoot: "/w/demo",
    userName: "Ada",
    setUserName: vi.fn(),
  }),
}));
vi.mock("@/hooks/useFileTree", () => ({
  useFileTree: () => ({
    state: { children: [] },
    repos: [],
    reload: vi.fn(),
    crawl: vi.fn(),
  }),
}));
vi.mock("@/hooks/useTodos", () => ({
  useTodos: () => ({ board: null, error: null, refresh: vi.fn() }),
}));
vi.mock("@/hooks/useSettings", () => ({
  useSettings: () => ({ settings: null, setSettings: vi.fn() }),
}));
vi.mock("@/hooks/useConnections", () => ({
  useConnections: () => ({
    connections: [],
    loading: false,
    error: null,
    refresh: vi.fn(),
  }),
}));
vi.mock("@/services/HarnessUpdatesService", () => ({
  announceHarnessUpdates: vi.fn(),
}));
vi.mock("@/components/settings/settingsView/SettingsView", () => ({
  // Like the real one: the connection is read only when Settings starts.
  default: function SettingsView(props: { initialConnection?: string | null }) {
    const [opened] = useState(props.initialConnection);
    return <div data-testid="settings">{opened}</div>;
  },
}));
vi.mock("@/hooks/useRuns", () => ({
  useRuns: () => ({
    runs: state.runs,
    loading: false,
    fetchedAt: 0,
    upsertRun: vi.fn(),
    refresh: vi.fn(),
    error: null,
  }),
}));
vi.mock("@/hooks/useChannels", () => ({
  useChannels: () => ({ channels: [], projectChannels: [], refresh: vi.fn() }),
}));
vi.mock("@/hooks/useTheme", () => ({
  useTheme: () => ({ theme: "dark", setTheme: vi.fn() }),
}));
vi.mock("@/hooks/useMemoryIndex", () => ({
  useMemoryIndex: () => ({
    queuePending: 0,
    userPending: 0,
    files: [],
    error: null,
    refresh: vi.fn(),
  }),
}));
vi.mock("@/hooks/useReadTracking", () => ({ useReadTracking: vi.fn() }));
vi.mock("@/hooks/useComposerSourcesState", () => ({
  useComposerSourcesState: () => ({}),
}));
vi.mock("@/hooks/usePanelOpen", () => ({
  usePanelOpen: () => [true, vi.fn()],
}));
vi.mock("@/hooks/usePanelWidth", () => ({
  usePanelWidth: () => [320, vi.fn()],
}));
vi.mock("@/hooks/usePhone", () => ({ usePhone: () => false }));
vi.mock("@/hooks/useServerWatch", () => ({
  useServerWatch: () => ({ offline: false, unauthorized: false, online: true }),
}));
vi.mock("@/components/globals/sidebar/Sidebar", () => ({
  default: () => <div>sidebar</div>,
}));
vi.mock("@/components/globals/mobileNav/MobileNav", () => ({
  default: () => null,
}));
vi.mock("@/components/globals/resizer/Resizer", () => ({
  default: () => null,
}));
vi.mock("@/components/globals/centerPanel/CenterPanel", () => ({
  default: (props: { home?: unknown; homeTitle?: string; run?: unknown }) => (
    <div>
      <span data-testid="home-title">{props.homeTitle ?? ""}</span>
      <div data-testid="home">{props.home as never}</div>
      {props.run ? <div>session view</div> : null}
    </div>
  ),
}));
vi.mock("@/components/home/homeScreen/HomeScreen", () => ({
  default: (props: {
    onStarting?: (start: {
      text: string;
      agent: string;
      connection: string;
    }) => void;
    onCreated: (run: never) => void;
  }) => (
    <div>
      <span>new session form</span>
      <button
        onClick={() => {
          props.onStarting?.({
            text: "count the files",
            agent: "Claude Pro",
            connection: "claude-pro",
          });
          props.onCreated(state.run as never);
        }}
      >
        start session
      </button>
    </div>
  ),
}));

function page(location: Partial<UiLocation> = {}) {
  const place: UiLocation = { ...HOME_LOCATION, ...location };
  return <WorkbenchPage location={place} />;
}

beforeEach(() => {
  window.localStorage.clear();
  state.run = makeRun({
    run_id: "S-1",
    kind: "session",
    status: "running",
    effective_status: "running",
  });
  state.runs = [];
  state.openRun.mockClear();
  state.go.mockClear();
});

afterEach(cleanup);

describe("a session that is starting", () => {
  it("keeps the starting page while the location is not on the run yet", () => {
    render(page());

    fireEvent.click(screen.getByRole("button", { name: "start session" }));

    // The route has not moved yet, but the form is already gone and the starting page shows.
    expect(screen.queryByText("new session form")).toBeNull();
    expect(screen.getByTestId("home-title").textContent).toBe(
      "count the files"
    );
    expect(screen.getByTestId("home").textContent).toContain("count the files");
    expect(state.openRun).toHaveBeenCalledWith("S-1");
  });

  it("shows the session once the location names the run", () => {
    const { rerender } = render(page());

    fireEvent.click(screen.getByRole("button", { name: "start session" }));
    state.runs = [state.run];
    rerender(page({ runId: "S-1" }));

    expect(screen.getByText("session view")).toBeTruthy();
    expect(screen.getByTestId("home-title").textContent).toBe("");
  });
});

describe("the update toasts", () => {
  it("move an open Settings to the other provider", () => {
    render(page());
    const open = vi.mocked(announceHarnessUpdates).mock.calls[0][1];

    act(() => open("opencode"));
    expect(screen.getByTestId("settings").textContent).toBe("opencode");

    act(() => open("claude-pro"));
    expect(screen.getByTestId("settings").textContent).toBe("claude-pro");
  });
});
