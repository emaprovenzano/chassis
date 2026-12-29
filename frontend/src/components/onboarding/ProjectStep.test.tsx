// @vitest-environment jsdom
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { addProject, fetchSuggestions, planInit } from "@/api/ProjectsApi";
import { fetchBackup } from "@/api/MemoryApi";
import { setLanguage } from "@/libs/lang/i18n";
import ProjectStep from "./ProjectStep";

vi.mock("@/api/ProjectsApi", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/api/ProjectsApi")>()),
  planInit: vi.fn(),
  addProject: vi.fn(),
  fetchProjects: vi.fn().mockResolvedValue([]),
  fetchSuggestions: vi.fn().mockResolvedValue([]),
  folderDialogAvailable: vi.fn().mockResolvedValue({ available: false }),
}));
vi.mock("@/api/MemoryApi", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/api/MemoryApi")>()),
  fetchBackup: vi.fn(),
  listBackup: vi.fn().mockResolvedValue([]),
}));
vi.mock("@/services/RouteService", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/services/RouteService")>()),
  openProject: vi.fn(),
}));

function planOf(root: string) {
  return {
    root,
    meta: `${root}/.chassis`,
    repair: false,
    broad: false,
    warnings: [],
    steps: [],
    changes: 1,
    has_material: true,
    needs_conventions: false,
    has_memory: false,
    memory_has_content: false,
  };
}

beforeEach(async () => {
  vi.mocked(planInit).mockReset();
  vi.mocked(addProject).mockReset();
  vi.mocked(fetchSuggestions).mockReset().mockResolvedValue([]);
  vi.mocked(fetchBackup)
    .mockReset()
    .mockResolvedValue({ backup: "", restorable: [] } as never);
  await setLanguage("en");
});
afterEach(cleanup);

function trustStatus(): string {
  const found = screen
    .getAllByRole("status")
    .find((item) => item.classList.contains("trust-step__status"));
  return found?.textContent ?? "";
}

describe("ProjectStep trust", () => {
  it("shows the choice and clears it when the path is edited or another folder is picked", async () => {
    vi.mocked(fetchSuggestions).mockResolvedValue(["/w/next"]);
    vi.mocked(planInit).mockResolvedValueOnce(planOf("/w/app") as never);
    render(<ProjectStep onBack={vi.fn()} onSkip={vi.fn()} onAdded={vi.fn()} />);

    fireEvent.change(screen.getByLabelText("Project folder"), {
      target: { value: "/w/app" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Check git" }));
    await screen.findByText(/Git repo found.*\/w\/app/);

    const add = () =>
      screen.getByRole("button", { name: "Add project" }) as HTMLButtonElement;
    expect(add().disabled).toBe(true);
    fireEvent.click(screen.getByRole("button", { name: "Trust" }));
    expect(
      screen.getByRole("button", { name: "Trust" }).getAttribute("aria-pressed")
    ).toBe("true");
    expect(trustStatus()).toBe("This project will be trusted.");
    expect(add().disabled).toBe(false);

    // editing the path clears the choice and turns Add project off
    fireEvent.change(screen.getByLabelText("Project folder"), {
      target: { value: "/w/other" },
    });
    expect(add().disabled).toBe(true);
    expect(screen.queryByRole("button", { name: "Trust" })).toBeNull();

    // checking the new folder asks again, with no choice made
    vi.mocked(planInit).mockResolvedValueOnce(planOf("/w/other") as never);
    fireEvent.click(screen.getByRole("button", { name: "Check git" }));
    await screen.findByText(/Git repo found.*\/w\/other/);
    expect(
      screen.getByRole("button", { name: "Trust" }).getAttribute("aria-pressed")
    ).toBe("false");
    expect(trustStatus()).toBe("");
    expect(add().disabled).toBe(true);

    // picking another folder does the same
    fireEvent.click(screen.getByRole("button", { name: "Trust" }));
    expect(add().disabled).toBe(false);
    vi.mocked(planInit).mockResolvedValueOnce(planOf("/w/next") as never);
    fireEvent.click(await screen.findByText("/w/next"));
    await screen.findByText(/Git repo found.*\/w\/next/);
    await waitFor(() => expect(add().disabled).toBe(true));
    expect(
      screen.getByRole("button", { name: "Trust" }).getAttribute("aria-pressed")
    ).toBe("false");
    expect(trustStatus()).toBe("");
    fireEvent.click(screen.getByRole("button", { name: "Trust" }));
    expect(add().disabled).toBe(false);
    expect(trustStatus()).toBe("This project will be trusted.");
  });
});
