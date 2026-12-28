// @vitest-environment jsdom
import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "@/api/config/apiClient";
import { createSession } from "@/api/SessionsApi";
import i18n from "@/libs/lang/i18n";
import { HOME_LOCATION, type UiLocation } from "@/utils/UrlStateUtils";
import WorkbenchPage from "./WorkbenchPage";

const state = vi.hoisted(() => ({
  openRun: vi.fn(),
  go: vi.fn(),
}));

vi.mock("@/api/SessionsApi", () => ({
  createSession: vi.fn(),
  sendMessage: vi.fn(),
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
    connections: [
      {
        id: "antigravity",
        label: "Antigravity",
        harness: "antigravity",
        harness_label: "Antigravity",
        models: ["gemini-3-pro"],
        available: true,
        reason: null,
      },
    ],
    loading: false,
    error: null,
    refresh: vi.fn(),
  }),
}));
vi.mock("@/hooks/useRuns", () => ({
  useRuns: () => ({
    runs: [],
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
  useComposerSourcesState: () => ({ filePaths: [], loadFiles: vi.fn() }),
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
  default: (props: { home?: unknown; homeTitle?: string }) => (
    <div>
      <span data-testid="home-title">{props.homeTitle ?? ""}</span>
      <div data-testid="home">{props.home as never}</div>
    </div>
  ),
}));
vi.mock("@/components/memory/noRemoteBanner/NoRemoteBanner", () => ({
  default: () => null,
}));
vi.mock("@/components/home/gatherContext/GatherContext", () => ({
  default: () => null,
}));

function page(location: Partial<UiLocation> = {}) {
  const place: UiLocation = { ...HOME_LOCATION, ...location };
  return <WorkbenchPage location={place} />;
}

type ViewTransitionDocument = {
  startViewTransition?: (callback: () => void) => unknown;
};

beforeEach(() => {
  window.localStorage.clear();
  state.openRun.mockClear();
  state.go.mockClear();
  vi.mocked(createSession).mockReset();
});

afterEach(cleanup);

describe("a start the server refuses at once", () => {
  it("keeps the form and its message after the view transition runs late", async () => {
    const callbacks: Array<() => void> = [];
    (document as unknown as ViewTransitionDocument).startViewTransition = (
      callback
    ) => {
      callbacks.push(callback);
      return {};
    };
    vi.mocked(createSession).mockRejectedValue(
      new ApiError(400, "ANTIGRAVITY_RESTRICTED", {
        detail: {
          code: "ANTIGRAVITY_RESTRICTED",
          params: { project: "demo" },
          message: "ANTIGRAVITY_RESTRICTED",
        },
      })
    );
    render(page());
    const message = screen.getByLabelText("Message");
    fireEvent.change(message, { target: { value: "hello" } });

    await act(async () => {
      fireEvent.keyDown(message, { key: "Enter" });
    });

    const translated = i18n.t("common:errors.ANTIGRAVITY_RESTRICTED");
    await waitFor(() =>
      expect(screen.getByRole("alert").textContent).toBe(translated)
    );
    expect(callbacks).toHaveLength(1);

    act(() => {
      callbacks.splice(0).forEach((callback) => callback());
    });

    expect(screen.getByTestId("home-title").textContent).toBe("");
    expect(screen.getByRole("alert").textContent).toBe(translated);
  });
});
