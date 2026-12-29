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
import { addProject, planInit } from "@/api/ProjectsApi";
import { fetchBackup, listBackup } from "@/api/MemoryApi";
import { setLanguage } from "@/libs/lang/i18n";
import { openProject } from "@/services/RouteService";
import AddProjectModal from "./AddProjectModal";

vi.mock("@/api/ProjectsApi", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/api/ProjectsApi")>()),
  planInit: vi.fn(),
  addProject: vi.fn(),
  fetchSuggestions: vi.fn().mockResolvedValue([]),
  folderDialogAvailable: vi.fn().mockResolvedValue({ available: false }),
}));
vi.mock("@/api/MemoryApi", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/api/MemoryApi")>()),
  fetchBackup: vi.fn(),
  listBackup: vi.fn(),
}));
vi.mock("@/services/RouteService", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/services/RouteService")>()),
  openProject: vi.fn(),
}));

beforeEach(async () => {
  vi.mocked(planInit).mockReset();
  vi.mocked(addProject).mockReset();
  vi.mocked(openProject).mockReset();
  vi.mocked(fetchBackup)
    .mockReset()
    .mockResolvedValue({ backup: "", restorable: [] } as never);
  vi.mocked(listBackup).mockReset().mockResolvedValue([]);
  await setLanguage("en");
});
afterEach(cleanup);

describe("AddProjectModal", () => {
  it("says a registered folder is already added, opens it, and does not add it again", async () => {
    vi.mocked(planInit).mockResolvedValue({
      root: "/work/shop",
      meta: "/work/shop/.chassis",
      repair: true,
      broad: false,
      warnings: [],
      steps: [],
      changes: 0,
      already_registered: { id: "shop-1", name: "shop" },
    });
    const onClose = vi.fn();
    render(<AddProjectModal onAdded={vi.fn()} onClose={onClose} />);

    fireEvent.change(screen.getByLabelText("Project folder"), {
      target: { value: "/work/shop" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Check git" }));

    expect(await screen.findByText("Already added: shop")).toBeTruthy();
    expect(
      (screen.getByRole("button", { name: /Next/ }) as HTMLButtonElement)
        .disabled
    ).toBe(true);

    fireEvent.click(screen.getByRole("button", { name: "Open project" }));
    expect(onClose).toHaveBeenCalled();
    expect(openProject).toHaveBeenCalledWith("shop-1");
    expect(addProject).not.toHaveBeenCalled();
  });

  it("shows the git-init item in the plan tree, with the files chassis writes", async () => {
    vi.mocked(planInit).mockResolvedValue({
      root: "/work/new-app",
      meta: "/work/new-app/.chassis",
      repair: false,
      broad: false,
      warnings: [],
      steps: [
        { action: "create", path: ".git", note: "git init" },
        { action: "create", path: ".chassis/chassis.toml", note: "" },
        { action: "create", path: "CLAUDE.md", note: "chassis block" },
      ],
      changes: 3,
      needs_conventions: false,
      already_registered: null,
      copy_of: null,
    });
    render(<AddProjectModal onAdded={vi.fn()} onClose={vi.fn()} />);

    fireEvent.change(screen.getByLabelText("Project folder"), {
      target: { value: "/work/new-app" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Check git" }));
    fireEvent.click(await screen.findByRole("button", { name: /Next/ }));

    expect(
      await screen.findByText("Do you trust the authors of this folder?")
    ).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Trust" }));

    expect(await screen.findByText("Confirm")).toBeTruthy();
    expect(screen.getByText(".git/")).toBeTruthy();
    expect(screen.getByText(/A new git repo in this folder/)).toBeTruthy();
    expect(screen.getByText(".chassis/")).toBeTruthy();
  });

  it("shows a backend refusal and a plan warning in the interface language", async () => {
    await setLanguage("it");
    vi.mocked(planInit).mockRejectedValueOnce(
      new ApiError(
        400,
        "refusing /tmp/x: it is inside the system folder /tmp.",
        {
          detail: {
            code: "refuse_system",
            params: { path: "/tmp/x", system: "/tmp" },
            message: "refusing /tmp/x: it is inside the system folder /tmp.",
          },
        }
      )
    );
    render(<AddProjectModal onAdded={vi.fn()} onClose={vi.fn()} />);
    fireEvent.change(screen.getByLabelText("Cartella del progetto"), {
      target: { value: "/tmp/x" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Controlla git" }));

    expect(
      await screen.findByText(
        /Rifiutata \/tmp\/x: è dentro la cartella di sistema \/tmp/
      )
    ).toBeTruthy();

    vi.mocked(planInit).mockResolvedValueOnce({
      root: "/w/code",
      meta: "/w/code/.chassis",
      repair: false,
      broad: true,
      warnings: [
        {
          code: "broad",
          params: { path: "/w/code", count: 12, limit: 10 },
          text: "/w/code holds 12 git repos (more than 10): it looks like a code folder, not a project",
        },
      ],
      steps: [],
      changes: 1,
    });
    fireEvent.click(screen.getByRole("button", { name: "Controlla git" }));
    await waitFor(() =>
      expect(
        (screen.getByRole("button", { name: /Avanti/ }) as HTMLButtonElement)
          .disabled
      ).toBe(false)
    );
    fireEvent.click(screen.getByRole("button", { name: /Avanti/ }));
    expect(
      await screen.findByText(/contiene 12 repo git \(più di 10\)/)
    ).toBeTruthy();
  });

  it("offers a Memory step with a memory waiting from a .bundle and adds with it", async () => {
    vi.mocked(fetchBackup).mockResolvedValue({
      backup: "",
      backup_dir: "",
      export_name: "",
      stores: [],
      registered: [],
      restorable: [
        { id: "shop-1", name: "shop", source: "/tmp/waiting.bundle" },
      ],
    } as never);
    vi.mocked(listBackup).mockResolvedValue([
      {
        branch: "project/shop-1",
        kind: "project",
        id: "shop-1",
        name: "shop",
        updated: "2026-11-26T10:00:00+00:00",
      },
    ] as never);
    vi.mocked(planInit).mockResolvedValue({
      root: "/work/shop",
      meta: "/work/shop/.chassis",
      repair: false,
      broad: false,
      warnings: [],
      steps: [],
      changes: 0,
      has_material: false,
      needs_conventions: false,
    });
    vi.mocked(addProject).mockResolvedValue({
      id: "shop-2",
      name: "shop",
      context_written: true,
    } as never);
    render(<AddProjectModal onAdded={vi.fn()} onClose={vi.fn()} />);

    fireEvent.change(screen.getByLabelText("Project folder"), {
      target: { value: "/work/shop" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Check git" }));
    await screen.findByText(/Git repo found/);
    await waitFor(() => expect(fetchBackup).toHaveBeenCalled());
    fireEvent.click(screen.getByRole("button", { name: /Next/ }));

    expect(await screen.findByText("Step 2 of 4")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Import memory" }));
    fireEvent.click(await screen.findByRole("option", { name: /shop ·/ }));
    fireEvent.click(screen.getByRole("button", { name: /Next/ }));
    fireEvent.click(await screen.findByRole("button", { name: "Trust" }));
    expect(await screen.findByText(/replaces .chassis/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: /Add/ }));

    await waitFor(() =>
      expect(addProject).toHaveBeenCalledWith(
        "/work/shop",
        expect.objectContaining({ restore: "project/shop-1", trusted: true })
      )
    );
    expect(fetchBackup).toHaveBeenCalledTimes(1); // read once, passed to the dropdown
  });

  it("offers the memory step for a folder that already has .chassis and asks before replacing its memory", async () => {
    vi.mocked(fetchBackup).mockResolvedValue({
      backup: "",
      backup_dir: "",
      export_name: "",
      stores: [],
      registered: [],
      restorable: [
        { id: "shop-1", name: "shop", source: "/tmp/waiting.bundle" },
      ],
    } as never);
    vi.mocked(listBackup).mockResolvedValue([
      {
        branch: "project/shop-1",
        kind: "project",
        id: "shop-1",
        name: "shop",
        updated: "2026-11-26T10:00:00+00:00",
      },
    ] as never);
    vi.mocked(planInit).mockResolvedValue({
      root: "/work/shop",
      meta: "/work/shop/.chassis",
      repair: true,
      has_memory: true,
      broad: false,
      warnings: [],
      steps: [],
      changes: 0,
      memory_has_content: true,
    });
    vi.mocked(addProject).mockResolvedValue({
      id: "shop-2",
      name: "shop",
      context_written: true,
    } as never);
    render(<AddProjectModal onAdded={vi.fn()} onClose={vi.fn()} />);

    fireEvent.change(screen.getByLabelText("Project folder"), {
      target: { value: "/work/shop" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Check git" }));
    await screen.findByText(/Already set up with chassis/);
    await waitFor(() => expect(fetchBackup).toHaveBeenCalled());
    fireEvent.click(screen.getByRole("button", { name: /Next/ }));

    expect(await screen.findByText("Step 2 of 4")).toBeTruthy(); // folder, memory, confirm
    const picker = screen.getByRole("button", { name: "Import memory" });
    await waitFor(() => expect(picker.hasAttribute("disabled")).toBe(false));
    fireEvent.click(picker);
    fireEvent.click(await screen.findByRole("option", { name: /shop ·/ }));

    expect(screen.getByText(/This folder's memory has content/)).toBeTruthy();
    // not before the explicit yes
    expect(
      (screen.getByRole("button", { name: /Next/ }) as HTMLButtonElement)
        .disabled
    ).toBe(true);
    fireEvent.click(screen.getByLabelText("Replace this folder's memory"));
    await waitFor(() =>
      expect(
        (screen.getByRole("button", { name: /Next/ }) as HTMLButtonElement)
          .disabled
      ).toBe(false)
    );
    expect(
      (
        screen.getByLabelText(
          "Replace this folder's memory"
        ) as HTMLInputElement
      ).checked
    ).toBe(true);

    // the yes belongs to /work/shop: another folder asks again
    fireEvent.click(screen.getByRole("button", { name: /Back/ }));
    vi.mocked(planInit).mockResolvedValueOnce({
      root: "/work/other",
      meta: "/work/other/.chassis",
      repair: true,
      has_memory: true,
      broad: false,
      warnings: [],
      steps: [],
      changes: 0,
      memory_has_content: true,
    });
    fireEvent.change(screen.getByLabelText("Project folder"), {
      target: { value: "/work/other" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Check git" }));
    await screen.findByText(/Already set up with chassis/);
    fireEvent.click(screen.getByRole("button", { name: /Next/ }));
    expect(
      (
        screen.getByLabelText(
          "Replace this folder's memory"
        ) as HTMLInputElement
      ).checked
    ).toBe(false);
    expect(
      (screen.getByRole("button", { name: /Next/ }) as HTMLButtonElement)
        .disabled
    ).toBe(true);

    fireEvent.click(screen.getByLabelText("Replace this folder's memory"));
    fireEvent.click(screen.getByRole("button", { name: /Next/ }));
    fireEvent.click(await screen.findByRole("button", { name: "Trust" }));
    expect(await screen.findByText(/The chosen memory replaces/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: /Add/ }));

    await waitFor(() =>
      expect(addProject).toHaveBeenCalledWith(
        "/work/other",
        expect.objectContaining({
          restore: "project/shop-1",
          confirm: true,
          trusted: true,
        })
      )
    );
  });

  it("imports over the empty templates of an existing .chassis with no confirmation", async () => {
    vi.mocked(fetchBackup).mockResolvedValue({
      backup: "git@example.com:me/chassis-memory.git",
      backup_dir: "",
      export_name: "",
      stores: [],
      registered: [],
      restorable: [],
    } as never);
    vi.mocked(listBackup).mockResolvedValue([
      {
        branch: "project/shop-1",
        kind: "project",
        id: "shop-1",
        name: "shop",
        updated: "2026-11-26T10:00:00+00:00",
      },
    ] as never);
    vi.mocked(planInit).mockResolvedValue({
      root: "/work/shop",
      meta: "/work/shop/.chassis",
      repair: true,
      has_memory: true,
      broad: false,
      warnings: [],
      steps: [],
      changes: 0,
      memory_has_content: false,
    });
    vi.mocked(addProject).mockResolvedValue({
      id: "shop-2",
      name: "shop",
      context_written: true,
    } as never);
    render(<AddProjectModal onAdded={vi.fn()} onClose={vi.fn()} />);

    fireEvent.change(screen.getByLabelText("Project folder"), {
      target: { value: "/work/shop" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Check git" }));
    await screen.findByText(/Already set up with chassis/);
    await waitFor(() => expect(fetchBackup).toHaveBeenCalled());
    fireEvent.click(screen.getByRole("button", { name: /Next/ }));
    const picker = screen.getByRole("button", { name: "Import memory" });
    await waitFor(() => expect(picker.hasAttribute("disabled")).toBe(false));
    fireEvent.click(picker);
    fireEvent.click(await screen.findByRole("option", { name: /shop ·/ }));

    expect(screen.getByText(/still on its empty templates/)).toBeTruthy();
    expect(screen.queryByLabelText("Replace this folder's memory")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: /Next/ }));
    fireEvent.click(await screen.findByRole("button", { name: "Trust" }));
    fireEvent.click(screen.getByRole("button", { name: /Add/ }));

    await waitFor(() =>
      expect(addProject).toHaveBeenCalledWith(
        "/work/shop",
        expect.objectContaining({
          restore: "project/shop-1",
          confirm: false,
          trusted: true,
        })
      )
    );
  });

  it("offers the folder's memory and asks before replacing it when repair is false and has_memory is true", async () => {
    vi.mocked(fetchBackup).mockResolvedValue({
      backup: "git@example.com:me/chassis-memory.git",
      backup_dir: "",
      export_name: "",
      stores: [],
      registered: [],
      restorable: [],
    } as never);
    vi.mocked(listBackup).mockResolvedValue([
      {
        branch: "project/shop-1",
        kind: "project",
        id: "shop-1",
        name: "shop",
        updated: "2026-11-26T10:00:00+00:00",
      },
    ] as never);
    vi.mocked(planInit).mockResolvedValue({
      root: "/work/hand",
      meta: "/work/hand/.chassis",
      repair: false,
      has_memory: true,
      memory_has_content: true,
      broad: false,
      warnings: [],
      steps: [],
      changes: 1,
      has_material: true,
      needs_conventions: false,
    });
    vi.mocked(addProject).mockResolvedValue({
      id: "hand-1",
      name: "hand",
      context_written: true,
    } as never);
    render(<AddProjectModal onAdded={vi.fn()} onClose={vi.fn()} />);

    fireEvent.change(screen.getByLabelText("Project folder"), {
      target: { value: "/work/hand" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Check git" }));
    await screen.findByText(/Git repo found/);
    await waitFor(() => expect(fetchBackup).toHaveBeenCalled());
    fireEvent.click(screen.getByRole("button", { name: /Next/ }));

    expect(await screen.findByText("Step 2 of 4")).toBeTruthy();
    expect(
      screen.getByText(
        "This folder already has a memory: it stays as it is unless you choose another one here."
      )
    ).toBeTruthy();
    const picker = screen.getByRole("button", { name: "Import memory" });
    await waitFor(() => expect(picker.hasAttribute("disabled")).toBe(false));
    fireEvent.click(picker);
    expect(
      screen.queryByRole("option", { name: /None — start from scratch/ })
    ).toBeNull();
    expect(
      screen.getByRole("option", { name: "Keep this folder's memory" })
    ).toBeTruthy();
    fireEvent.click(await screen.findByRole("option", { name: /shop ·/ }));

    expect(screen.getByText(/This folder's memory has content/)).toBeTruthy();
    const next = () =>
      screen.getByRole("button", { name: /Next/ }) as HTMLButtonElement;
    expect(next().disabled).toBe(true);
    fireEvent.click(screen.getByLabelText("Replace this folder's memory"));
    await waitFor(() => expect(next().disabled).toBe(false));
    fireEvent.click(next());
    fireEvent.click(await screen.findByRole("button", { name: "Trust" }));
    fireEvent.click(
      screen.getByRole("button", { name: /Apply and add|^Add$/ })
    );

    await waitFor(() =>
      expect(addProject).toHaveBeenCalledWith(
        "/work/hand",
        expect.objectContaining({
          restore: "project/shop-1",
          confirm: true,
          trusted: true,
        })
      )
    );
  });

  it("says a repo with a hand-made memory keeps it, both at its root and from a subfolder", async () => {
    const handPlan = {
      root: "/work/hand",
      meta: "/work/hand/.chassis",
      repair: false,
      has_memory: true,
      broad: false,
      warnings: [],
      steps: [],
      changes: 1,
      has_material: true,
      needs_conventions: false,
    };
    vi.mocked(planInit).mockResolvedValueOnce(handPlan as never);
    render(<AddProjectModal onAdded={vi.fn()} onClose={vi.fn()} />);
    fireEvent.change(screen.getByLabelText("Project folder"), {
      target: { value: "/work/hand" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Check git" }));
    expect(
      await screen.findByText(
        "Git repo found, with its memory in .chassis/: /work/hand"
      )
    ).toBeTruthy();

    vi.mocked(planInit).mockResolvedValueOnce(handPlan as never);
    fireEvent.change(screen.getByLabelText("Project folder"), {
      target: { value: "/work/hand/src" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Check git" }));
    expect(
      await screen.findByText(
        "hand/src is inside the git repo hand: the project will be hand, with its memory in .chassis/: /work/hand"
      )
    ).toBeTruthy();
  });

  it("says in the confirmation that a hand-made memory stays when there is no backup menu", async () => {
    vi.mocked(planInit).mockResolvedValue({
      root: "/work/hand",
      meta: "/work/hand/.chassis",
      repair: false,
      has_memory: true,
      broad: false,
      warnings: [],
      steps: [{ action: "create", path: ".chassis/chassis.toml", note: "" }],
      changes: 1,
      has_material: true,
      needs_conventions: false,
    });
    render(<AddProjectModal onAdded={vi.fn()} onClose={vi.fn()} />);
    fireEvent.change(screen.getByLabelText("Project folder"), {
      target: { value: "/work/hand" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Check git" }));
    await screen.findByText(
      "Git repo found, with its memory in .chassis/: /work/hand"
    );
    expect(screen.queryByRole("button", { name: "Import memory" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: /Next/ }));
    fireEvent.click(await screen.findByRole("button", { name: "Trust" }));
    await screen.findByRole("heading", { name: "Confirm" });

    const hint = screen.getByText(
      "This folder already has a memory: it stays as it is."
    );
    const tree = document.querySelector(".add-tree");
    expect(tree).toBeTruthy();
    expect(
      hint.compareDocumentPosition(tree as Node) &
        Node.DOCUMENT_POSITION_FOLLOWING
    ).toBeTruthy();
  });

  it("follows its content instead of a fixed wizard height", async () => {
    // The shell reports the height of the step it shows, once its height is released.
    const height = vi
      .spyOn(HTMLElement.prototype, "offsetHeight", "get")
      .mockImplementation(function (this: HTMLElement) {
        if (!this.classList.contains("modal")) {
          return 0;
        }
        if (this.style.getPropertyValue("--modal-h") !== "auto") {
          return 300; // the first step's height
        }
        return this.textContent?.includes("Step 2") ? 420 : 300;
      });
    vi.mocked(planInit).mockResolvedValue({
      root: "/work/shop",
      meta: "/work/shop/.chassis",
      repair: false,
      broad: false,
      warnings: [],
      steps: [],
      changes: 0,
      has_material: false,
      needs_conventions: false,
    });
    render(<AddProjectModal onAdded={vi.fn()} onClose={vi.fn()} />);
    const shell = screen.getByRole("dialog");
    await waitFor(() =>
      expect(shell.style.getPropertyValue("--modal-h")).toBe("300px")
    );

    fireEvent.change(screen.getByLabelText("Project folder"), {
      target: { value: "/work/shop" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Check git" }));
    await screen.findByText(/Git repo found/);
    fireEvent.click(screen.getByRole("button", { name: /Next/ }));

    await waitFor(() =>
      expect(shell.style.getPropertyValue("--modal-h")).toBe("420px")
    );
    height.mockRestore();
  });
});
