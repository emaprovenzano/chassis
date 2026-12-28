// @vitest-environment jsdom
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "@/api/config/apiClient";
import {
  fetchAppSettings,
  fetchTrustItems,
  importMemory,
  trustProject,
} from "@/services/ProjectsService";
import {
  getEditors,
  getProjectSettings,
  putProjectSettings,
} from "@/services/SettingsService";
import { showErrorToast, showSuccessToast } from "@/utils/feedback/ToastUtils";
import { setLanguage } from "@/libs/lang/i18n";
import type { ProjectSectionData } from "@/hooks/useProjectSectionData";
import ProjectSection from "./ProjectSection";

vi.mock("@/services/ProjectService", () => ({
  fetchProject: vi.fn().mockResolvedValue({
    name: "shop",
    root: "/work/shop",
    meta_dir: "/work/shop/.chassis",
  }),
}));
vi.mock("@/services/MemoryService", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/services/MemoryService")>()),
  fetchBackup: vi.fn(),
  listBackup: vi.fn(),
}));
vi.mock("@/services/ProjectsService", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/services/ProjectsService")>()),
  importMemory: vi.fn(),
  fetchAppSettings: vi.fn(),
  fetchTrustItems: vi.fn(),
  trustProject: vi.fn(),
}));
vi.mock("@/services/SettingsService", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/services/SettingsService")>()),
  getEditors: vi.fn(),
  getProjectSettings: vi.fn(),
  putProjectSettings: vi.fn(),
  putSettings: vi.fn(),
}));
vi.mock("@/services/RouteService", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/services/RouteService")>()),
  currentProjectId: vi.fn(() => "shop-1"),
}));
vi.mock("@/utils/feedback/ToastUtils", () => ({
  showErrorToast: vi.fn(),
  showSuccessToast: vi.fn(),
  showWarnToast: vi.fn(),
}));

import { fetchBackup, listBackup } from "@/services/MemoryService";

const STATUS = {
  backup: "git@example.com:me/chassis-memory.git",
  backup_dir: "",
  export_name: "x.bundle",
  stores: [],
  registered: ["shop-1"],
  restorable: [],
};

const EDITORS = [
  { command: "/usr/bin/code", label: "VS Code", icon: "" },
  { command: "/usr/bin/zed", label: "Zed", icon: "" },
];

const PROJECT = {
  name: "shop",
  root: "/work/shop",
  meta_dir: "/work/shop/.chassis",
};

/** What Settings read when it opened. */
const DATA: ProjectSectionData = {
  info: PROJECT as never,
  backupStatus: STATUS as never,
  editors: [{ path: ".", editor: "/usr/bin/code" }],
};

beforeEach(async () => {
  vi.mocked(fetchBackup)
    .mockReset()
    .mockResolvedValue(STATUS as never);
  vi.mocked(listBackup)
    .mockReset()
    .mockResolvedValue([
      {
        branch: "project/shop-1",
        kind: "project",
        id: "shop-1",
        name: "shop",
        updated: "2026-11-26T10:00:00+00:00",
      },
      {
        branch: "project/shop-2",
        kind: "project",
        id: "shop-2",
        name: "other",
        updated: "2026-11-25T10:00:00+00:00",
      },
    ] as never);
  vi.mocked(importMemory)
    .mockReset()
    .mockResolvedValue({
      id: "shop-1",
      name: "shop",
    } as never);
  vi.mocked(fetchAppSettings)
    .mockReset()
    .mockResolvedValue({
      editor: { command: "", resolved: "/usr/bin/code" },
      editors: EDITORS,
    } as never);
  vi.mocked(fetchTrustItems)
    .mockReset()
    .mockResolvedValue([{ kind: "file", path: ".mcp.json" }] as never);
  vi.mocked(trustProject)
    .mockReset()
    .mockResolvedValue({ id: "shop-1", name: "shop", trusted: true } as never);
  vi.mocked(getEditors).mockReset().mockResolvedValue(EDITORS);
  vi.mocked(getProjectSettings)
    .mockReset()
    .mockResolvedValue({
      git: {},
      checks: [],
      editors: [{ path: ".", editor: "/usr/bin/code" }],
    } as never);
  vi.mocked(putProjectSettings)
    .mockReset()
    .mockImplementation(
      async (patch) =>
        ({
          git: {},
          checks: [],
          editors: patch.editors ?? [],
        }) as never
    );
  await setLanguage("en");
});
afterEach(cleanup);

function renderSection(data: ProjectSectionData | null = DATA) {
  return render(
    <ProjectSection
      data={data}
      settings={null}
      onSaved={vi.fn()}
      projectName="shop"
    />
  );
}

describe("ProjectSection's editors", () => {
  it("writes the root row with a fixed slash, and saves the chosen editor", async () => {
    renderSection();

    const row = await screen.findByRole("group", { name: "Editor for /" });
    const path = screen.getAllByLabelText("Path")[0] as HTMLInputElement;
    expect(path.value).toBe(""); // the slash is an adornment, never the value
    expect(document.querySelector(".project-editors__slash")?.textContent).toBe(
      "/"
    );

    fireEvent.click(within(row).getByRole("button", { name: "Editor for /" }));
    fireEvent.click(await screen.findByRole("button", { name: "Zed" }));
    fireEvent.click(screen.getByRole("button", { name: "Save" }));

    await waitFor(() =>
      expect(putProjectSettings).toHaveBeenCalledWith({
        editors: [{ path: ".", editor: "/usr/bin/zed" }],
      })
    );
  });

  it("labels the columns once and keeps the add in the card header", async () => {
    renderSection();
    await screen.findByRole("group", { name: "Editor for /" });

    const card = screen.getByRole("region", {
      name: "Editor for this project",
    });
    const grid = card.querySelector(".project-editors") as HTMLElement;
    expect(within(grid).getAllByText("Path")).toHaveLength(1);
    expect(within(grid).getAllByText("Editor")).toHaveLength(1);
    expect(
      within(card).getByRole("button", { name: "Add editor" })
    ).toBeTruthy();
  });

  it("keeps the remove icon in the grid but hidden with one row, and shows it with two", async () => {
    renderSection();
    await screen.findByRole("group", { name: "Editor for /" });
    expect(screen.queryByRole("button", { name: "Remove row" })).toBeNull();
    const hidden = document.querySelector(".project-editors__remove");
    expect(hidden?.getAttribute("aria-hidden")).toBe("true");
    expect(hidden?.getAttribute("tabindex")).toBe("-1");

    fireEvent.click(screen.getByRole("button", { name: "Add editor" }));
    expect(
      (await screen.findAllByRole("button", { name: "Remove row" })).length
    ).toBe(2);
  });

  it("adds a second row with a folder inside the project", async () => {
    renderSection();
    await screen.findByRole("group", { name: "Editor for /" });
    fireEvent.click(screen.getByRole("button", { name: "Add editor" }));
    const paths = screen.getAllByLabelText("Path");
    fireEvent.change(paths[1], { target: { value: "backend" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));

    await waitFor(() =>
      expect(putProjectSettings).toHaveBeenCalledWith({
        editors: [
          { path: ".", editor: "/usr/bin/code" },
          { path: "backend", editor: "/usr/bin/code" },
        ],
      })
    );
  });

  it("keeps the other rows' paths when one is removed", async () => {
    renderSection();
    await screen.findByRole("group", { name: "Editor for /" });
    fireEvent.click(screen.getByRole("button", { name: "Add editor" }));
    fireEvent.click(screen.getByRole("button", { name: "Add editor" }));
    fireEvent.change(screen.getAllByLabelText("Path")[1], {
      target: { value: "backend" },
    });
    fireEvent.change(screen.getAllByLabelText("Path")[2], {
      target: { value: "docs" },
    });

    fireEvent.click(screen.getAllByRole("button", { name: "Remove row" })[0]);

    const left = screen.getAllByLabelText("Path") as HTMLInputElement[];
    expect(left.map((input) => input.value)).toEqual(["backend", "docs"]);
  });

  it("shows a refused path under its own line", async () => {
    vi.mocked(putProjectSettings).mockRejectedValueOnce(
      new ApiError(400, "invalid", {
        detail: { code: "editor_path_invalid", params: { path: "backend" } },
      })
    );
    renderSection();
    await screen.findByRole("group", { name: "Editor for /" });
    fireEvent.click(screen.getByRole("button", { name: "Add editor" }));
    fireEvent.change(screen.getAllByLabelText("Path")[1], {
      target: { value: "backend" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));

    expect(
      await screen.findByText(
        "The path backend is not valid: it must stay inside the project and exist."
      )
    ).toBeTruthy();
  });
});

describe("ProjectSection's memory import", () => {
  it("has no section without a backup repository", () => {
    renderSection({
      ...DATA,
      backupStatus: { backup: "", restorable: [] } as never,
    });
    expect(screen.queryByRole("button", { name: "Import" })).toBeNull();
  });

  it("has the section for a memory waiting from a .bundle", async () => {
    renderSection({
      ...DATA,
      backupStatus: {
        backup: "",
        backup_dir: "",
        export_name: "",
        stores: [],
        registered: [],
        restorable: [
          { id: "shop-2", name: "other", source: "/tmp/waiting.bundle" },
        ],
      } as never,
    });
    expect(await screen.findByRole("button", { name: "Import" })).toBeTruthy();
    expect(listBackup).toHaveBeenCalledWith("/tmp/waiting.bundle");
  });

  it("imports the chosen memory", async () => {
    renderSection();
    const trigger = await screen.findByRole("button", {
      name: "Import memory",
    });
    await waitFor(() => expect(listBackup).toHaveBeenCalled());
    fireEvent.click(trigger);
    fireEvent.click(await screen.findByRole("option", { name: /other ·/ }));
    fireEvent.click(screen.getByRole("button", { name: "Import" }));

    await waitFor(() =>
      expect(importMemory).toHaveBeenCalledWith(
        "shop-1",
        "project/shop-2",
        false
      )
    );
    expect(showSuccessToast).toHaveBeenCalled();
  });

  it("asks before replacing a memory that has content, then imports with the confirmation", async () => {
    vi.mocked(importMemory)
      .mockRejectedValueOnce(
        new ApiError(409, "this memory has content", {
          detail: {
            code: "memory_has_content",
            message: "this memory has content",
          },
        })
      )
      .mockResolvedValueOnce({ id: "shop-1", name: "shop" } as never);
    renderSection();
    const trigger = await screen.findByRole("button", {
      name: "Import memory",
    });
    await waitFor(() => expect(listBackup).toHaveBeenCalled());
    fireEvent.click(trigger);
    fireEvent.click(await screen.findByRole("option", { name: /other ·/ }));
    fireEvent.click(screen.getByRole("button", { name: "Import" }));

    expect(
      await screen.findByText("Replace this project's memory?")
    ).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Replace" }));

    await waitFor(() =>
      expect(importMemory).toHaveBeenLastCalledWith(
        "shop-1",
        "project/shop-2",
        true
      )
    );
    expect(showErrorToast).not.toHaveBeenCalled();
  });
});

describe("ProjectSection opens at its final height", () => {
  it("draws the cards and rows at the first render when the data is there", () => {
    renderSection();

    expect(screen.queryByText("Loading project…")).toBeNull();
    expect(screen.getAllByLabelText("Path")).toHaveLength(1);
    expect(
      screen.getByRole("region", { name: "Editor for this project" })
    ).toBeTruthy();
    expect(screen.getByText("/work/shop")).toBeTruthy();
  });

  it("shows only the loading state until the data arrives, then the cards", () => {
    const { rerender } = render(
      <ProjectSection
        data={null}
        settings={null}
        onSaved={vi.fn()}
        projectName="shop"
      />
    );
    expect(screen.getByText("Loading project…")).toBeTruthy();
    expect(
      screen.queryByRole("region", { name: "Editor for this project" })
    ).toBeNull();

    rerender(
      <ProjectSection
        data={DATA}
        settings={null}
        onSaved={vi.fn()}
        projectName="shop"
      />
    );
    expect(screen.queryByText("Loading project…")).toBeNull();
    expect(screen.getAllByLabelText("Path")).toHaveLength(1);
  });
});

describe("ProjectSection's trust", () => {
  function renderTrust(trusted: boolean) {
    const onAppearanceSaved = vi.fn();
    render(
      <ProjectSection
        data={{ ...DATA, info: { ...PROJECT, trusted } as never }}
        settings={null}
        onSaved={vi.fn()}
        onAppearanceSaved={onAppearanceSaved}
        projectName="shop"
      />
    );
    return onAppearanceSaved;
  }

  it("turns trust on with Save, after the dialog lists what it covers", async () => {
    const onAppearanceSaved = renderTrust(false);

    const toggle = await screen.findByRole("switch", { name: "Trusted" });
    fireEvent.click(toggle);
    expect(toggle.getAttribute("aria-checked")).toBe("true");
    expect(fetchTrustItems).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByText(".mcp.json")).toBeTruthy();
    expect(trustProject).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Trust" }));

    await waitFor(() =>
      expect(trustProject).toHaveBeenCalledWith("shop-1", true)
    );
    // The shell re-reads its list: its Restricted banner goes at once.
    await waitFor(() => expect(onAppearanceSaved).toHaveBeenCalled());
  });

  it("turns trust off with Save, without asking", async () => {
    vi.mocked(trustProject).mockResolvedValue({
      id: "shop-1",
      name: "shop",
      trusted: false,
    } as never);
    const onAppearanceSaved = renderTrust(true);

    fireEvent.click(await screen.findByRole("switch", { name: "Trusted" }));
    expect(trustProject).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Save" }));

    await waitFor(() =>
      expect(trustProject).toHaveBeenCalledWith("shop-1", false)
    );
    expect(screen.queryByRole("dialog")).toBeNull();
    await waitFor(() => expect(onAppearanceSaved).toHaveBeenCalled());
  });

  it("drops the trust draft on Cancel", async () => {
    renderTrust(false);

    const toggle = await screen.findByRole("switch", { name: "Trusted" });
    fireEvent.click(toggle);
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));

    expect(toggle.getAttribute("aria-checked")).toBe("false");
    expect(trustProject).not.toHaveBeenCalled();
  });

  it("keeps the draft and says why when the trust cannot be saved", async () => {
    vi.mocked(trustProject).mockRejectedValue(new Error("offline"));
    const onAppearanceSaved = renderTrust(true);

    const toggle = await screen.findByRole("switch", { name: "Trusted" });
    fireEvent.click(toggle);
    fireEvent.click(screen.getByRole("button", { name: "Save" }));

    await waitFor(() => expect(trustProject).toHaveBeenCalled());
    expect((await screen.findByRole("alert")).textContent).toBe("offline");
    expect(toggle.getAttribute("aria-checked")).toBe("false");
    expect(onAppearanceSaved).not.toHaveBeenCalled();
  });
});
