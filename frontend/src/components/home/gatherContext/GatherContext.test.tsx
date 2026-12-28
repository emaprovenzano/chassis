// @vitest-environment jsdom
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "@/api/config/apiClient";
import {
  applyContextPlan,
  estimateContextApply,
  estimateContextPlan,
  fetchContextScan,
  makeContextPlan,
  saveContextSources,
} from "@/api/ContextApi";
import "@/libs/lang/i18n";
import { showErrorToast } from "@/utils/feedback/ToastUtils";
import GatherContext from "./GatherContext";

vi.mock("@/utils/feedback/ToastUtils", () => ({
  showErrorToast: vi.fn(),
  showWarnToast: vi.fn(),
  showSuccessToast: vi.fn(),
}));

vi.mock("@/api/ContextApi", () => ({
  fetchContextScan: vi.fn(),
  estimateContextPlan: vi.fn(),
  makeContextPlan: vi.fn(),
  estimateContextApply: vi.fn(),
  applyContextPlan: vi.fn(),
  saveContextSources: vi.fn(),
}));

const SCAN = {
  little: true,
  sources: [] as string[],
  items: [
    {
      label: "meta/x-notes:old-context/architecture.md",
      kind: "meta",
      size: 120,
      guess: "architecture",
      state: "new",
      reason: "",
    },
    {
      label: "meta/x-notes:design/mock.png",
      kind: "meta",
      size: 9,
      guess: "?",
      state: "skipped",
      reason: "not text",
    },
  ],
};

beforeEach(() => {
  vi.mocked(fetchContextScan).mockResolvedValue(SCAN);
  vi.mocked(estimateContextPlan).mockResolvedValue({
    sources: 1,
    calls: 1,
    tokens: 321,
    connection: "claude",
    model: "haiku",
  });
  vi.mocked(makeContextPlan).mockResolvedValue({
    file: "/state/context/plan.md",
    rows: [
      {
        source: "meta/x-notes:old-context/architecture.md",
        target: "context/architecture.md",
        action: "convert",
        reason: "describes components",
        hash: "abc",
      },
    ],
  });
  vi.mocked(estimateContextApply).mockResolvedValue({
    sources: 1,
    calls: 1,
    tokens: 777,
    connection: "claude",
    model: "haiku",
  });
  vi.mocked(applyContextPlan).mockResolvedValue({
    results: [
      {
        source: "meta/x-notes:old-context/architecture.md",
        target: "context/architecture.md",
        status: "done",
        detail: "",
      },
    ],
  });
});

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

describe("GatherContext", () => {
  it("shows nothing for a project that already has context", async () => {
    vi.mocked(fetchContextScan).mockResolvedValue({ ...SCAN, little: false });
    const { container } = render(<GatherContext />);
    await waitFor(() => expect(fetchContextScan).toHaveBeenCalled());
    expect(container.textContent).toBe("");
  });

  it("takes extra paths and keeps them", async () => {
    vi.mocked(saveContextSources).mockResolvedValue({ sources: ["/n"] });
    render(<GatherContext />);
    fireEvent.click(
      await screen.findByRole("button", { name: "Gather existing AI context" })
    );
    fireEvent.change(screen.getByRole("textbox"), {
      target: { value: "/n\n\n /m " },
    });
    fireEvent.click(screen.getByRole("button", { name: "Read them" }));
    await waitFor(() =>
      expect(saveContextSources).toHaveBeenCalledWith(["/n", "/m"])
    );
  });

  it("shows no card when there is nothing new to gather, even for a thin context", async () => {
    vi.mocked(fetchContextScan).mockResolvedValue({
      ...SCAN,
      items: [
        {
          label: "app:survey",
          kind: "survey",
          size: 900,
          guess: "?",
          state: "survey",
          reason: "",
        },
      ],
    });
    const { container } = render(<GatherContext />);
    await waitFor(() => expect(fetchContextScan).toHaveBeenCalled());
    expect(container.textContent).toBe("");
  });

  it("shows the card with the number of files found", async () => {
    vi.mocked(fetchContextScan).mockResolvedValue(SCAN);
    render(<GatherContext />);
    expect(await screen.findByText(/1 file/)).toBeTruthy();
  });

  it("goes scan, confirm, plan, confirm, apply, and asks the model only after each confirmation", async () => {
    render(<GatherContext />);
    fireEvent.click(
      await screen.findByRole("button", { name: "Gather existing AI context" })
    );
    expect(screen.getByText("left out: not text")).toBeTruthy();
    expect(estimateContextPlan).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole("button", { name: "Continue" }));
    await screen.findByText(/about 321 tokens in 1 calls/);
    expect(makeContextPlan).not.toHaveBeenCalled();

    fireEvent.click(
      screen.getByRole("button", { name: "Ask and make the plan" })
    );
    await screen.findByText("context/architecture.md");
    expect(screen.getByText(/about 777 tokens/)).toBeTruthy();
    expect(applyContextPlan).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole("button", { name: "Apply the plan" }));
    await screen.findByText(/1 done/);
    expect(screen.getByText(/The sources were not changed/)).toBeTruthy();
  });

  it("says when there is no connection to ask", async () => {
    vi.mocked(estimateContextPlan).mockRejectedValue(
      new ApiError(409, "no connection")
    );
    render(<GatherContext />);
    fireEvent.click(
      await screen.findByRole("button", { name: "Gather existing AI context" })
    );
    fireEvent.click(screen.getByRole("button", { name: "Continue" }));
    await waitFor(() =>
      expect(showErrorToast).toHaveBeenCalledWith(
        expect.stringMatching(/choose one in Settings/)
      )
    );
    expect(makeContextPlan).not.toHaveBeenCalled();
  });
});
