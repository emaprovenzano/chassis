// @vitest-environment jsdom
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fetchBackup, listBackup } from "@/api/MemoryApi";
import { setLanguage } from "@/libs/lang/i18n";
import ImportMemory from "./ImportMemory";

vi.mock("@/api/MemoryApi", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/api/MemoryApi")>()),
  fetchBackup: vi.fn(),
  listBackup: vi.fn(),
}));

const STATUS = {
  backup: "git@example.com:me/chassis-memory.git",
  backup_dir: "",
  export_name: "me_chassis_mem_20261128-0900.bundle",
  stores: [],
  registered: ["shop-9"],
  restorable: [{ id: "shop-1", name: "shop", source: "elsewhere" }],
};

beforeEach(async () => {
  vi.mocked(fetchBackup)
    .mockReset()
    .mockResolvedValue(STATUS as never);
  vi.mocked(listBackup)
    .mockReset()
    .mockResolvedValue([
      {
        branch: "user",
        kind: "user",
        id: "",
        name: "",
        updated: "2026-11-27T10:00:00+00:00",
      },
      {
        branch: "project/shop-1",
        kind: "project",
        id: "shop-1",
        name: "shop",
        updated: "2026-11-26T10:00:00+00:00",
      },
      {
        branch: "project/shop-9",
        kind: "project",
        id: "shop-9",
        name: "other",
        updated: "2026-11-25T10:00:00+00:00",
      },
    ] as never);
  await setLanguage("en");
});
afterEach(cleanup);

async function open() {
  const trigger = await screen.findByRole("button", { name: "Import memory" });
  await waitFor(() => expect(trigger.hasAttribute("disabled")).toBe(false));
  fireEvent.click(trigger);
  await screen.findByRole("option", { name: /None — start from scratch/ });
}

describe("ImportMemory", () => {
  it("shows nothing when no backup repository is set", async () => {
    vi.mocked(fetchBackup).mockResolvedValue({
      backup: "",
      restorable: [],
    } as never);
    render(<ImportMemory value="" onChange={vi.fn()} />);
    await waitFor(() => expect(fetchBackup).toHaveBeenCalled());
    expect(screen.queryByRole("button", { name: "Import memory" })).toBeNull();
    expect(listBackup).not.toHaveBeenCalled();
  });

  it("lists the project memories by name and date, never the user memory, and starts from none", async () => {
    const onChange = vi.fn();
    render(<ImportMemory value="" onChange={onChange} />);
    await open();

    const items = screen.getAllByRole("option");
    expect(items.map((item) => item.textContent)).toEqual([
      "None — start from scratch",
      expect.stringContaining("shop ·"),
      expect.stringContaining("other ·"),
    ]);
    expect(screen.queryByText("user")).toBeNull();
    expect(listBackup).toHaveBeenCalledWith(STATUS.backup);

    fireEvent.click(screen.getByRole("option", { name: /shop ·/ }));
    expect(onChange).toHaveBeenCalledWith("project/shop-1");
  });

  it("disables a memory whose project is already on this machine", async () => {
    render(<ImportMemory value="" onChange={vi.fn()} />);
    await open();

    const here = screen.getByRole("option", { name: /other ·/ });
    expect(here.getAttribute("aria-disabled")).toBe("true");
    expect(here.textContent).toContain("already on this machine");
  });

  it("with keeps, the first option keeps this folder's memory and the hint offers a replacement", async () => {
    render(<ImportMemory value="" onChange={vi.fn()} keeps />);
    const trigger = await screen.findByRole("button", {
      name: "Import memory",
    });
    await waitFor(() => expect(trigger.hasAttribute("disabled")).toBe(false));
    fireEvent.click(trigger);
    const items = await screen.findAllByRole("option");

    expect(items.map((item) => item.textContent)).toEqual([
      "Keep this folder's memory",
      expect.stringContaining("shop ·"),
      expect.stringContaining("other ·"),
    ]);
    expect(
      screen.queryByRole("option", { name: /None — start from scratch/ })
    ).toBeNull();
    expect(
      screen.getByText("Or replace it with one from the backup repository.")
    ).toBeTruthy();
  });

  it("lists a waiting memory restored from a bundle with no backup repository", async () => {
    vi.mocked(fetchBackup).mockResolvedValue({
      backup: "",
      backup_dir: "",
      export_name: "",
      stores: [],
      registered: [],
      restorable: [
        { id: "shop-3", name: "shop", source: "/tmp/waiting.bundle" },
      ],
    } as never);
    vi.mocked(listBackup).mockResolvedValue([
      {
        branch: "project/shop-3",
        kind: "project",
        id: "shop-3",
        name: "shop",
        updated: "2026-11-26T10:00:00+00:00",
      },
    ] as never);
    render(<ImportMemory value="" onChange={vi.fn()} />);
    await open();

    expect(listBackup).toHaveBeenCalledWith("/tmp/waiting.bundle");
    expect(screen.getByRole("option", { name: /shop ·/ })).toBeTruthy();
  });

  it("merges the repository and the waiting sources without duplicates, waiting first", async () => {
    vi.mocked(fetchBackup).mockResolvedValue({
      ...STATUS,
      restorable: [
        { id: "shop-2", name: "waiting", source: "/tmp/waiting.bundle" },
      ],
    } as never);
    const waiting = {
      branch: "project/shop-2",
      kind: "project",
      id: "shop-2",
      name: "waiting",
      updated: "2026-11-26T10:00:00+00:00",
    };
    const repo = {
      branch: "project/shop-1",
      kind: "project",
      id: "shop-1",
      name: "shop",
      updated: "2026-11-25T10:00:00+00:00",
    };
    vi.mocked(listBackup).mockImplementation(
      async (source) =>
        (source === "/tmp/waiting.bundle"
          ? [waiting]
          : [repo, waiting]) as never
    );
    render(<ImportMemory value="" onChange={vi.fn()} />);
    await open();

    const items = screen
      .getAllByRole("option")
      .map((item) => item.textContent ?? "");
    expect(items[1]).toContain("waiting ·");
    expect(items.filter((text) => text.includes("waiting ·"))).toHaveLength(1);
    expect(listBackup).toHaveBeenCalledWith("/tmp/waiting.bundle");
    expect(listBackup).toHaveBeenCalledWith(STATUS.backup);
  });
});
