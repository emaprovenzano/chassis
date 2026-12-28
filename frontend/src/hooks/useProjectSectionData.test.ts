// @vitest-environment jsdom
import { renderHook } from "@testing-library/react";
import { act } from "react";
import { beforeEach, expect, it, vi } from "vitest";
import { fetchProject } from "@/services/ProjectService";
import { fetchBackup } from "@/services/MemoryService";
import {
  getProjectSettings,
  PROJECT_SETTINGS_CHANGED,
} from "@/services/SettingsService";
import type {
  BackupStatus,
  ProjectConventions,
  ProjectInfo,
} from "@/globals/ts/types/ResInterfaces";
import { useProjectSectionData } from "./useProjectSectionData";

vi.mock("@/services/ProjectService", () => ({ fetchProject: vi.fn() }));
vi.mock("@/services/MemoryService", () => ({ fetchBackup: vi.fn() }));
vi.mock("@/services/SettingsService", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/services/SettingsService")>()),
  getProjectSettings: vi.fn(),
}));

const INFO = {
  name: "shop",
  root: "/work/shop",
  meta_dir: "/work/shop/.chassis",
} as ProjectInfo;

const BACKUP = {
  backup: "git@example.com:me/memory.git",
  backup_dir: "",
  export_name: "x.bundle",
  stores: [],
  restorable: [],
  registered: [],
} as BackupStatus;

const ROWS = [{ path: ".", editor: "/usr/bin/code" }];

function deferred<T>() {
  let resolve!: (value: T) => void;
  const promise = new Promise<T>((settle) => {
    resolve = settle;
  });
  return { promise, resolve };
}

function conventions(
  editors: { path: string; editor: string }[]
): ProjectConventions {
  return { git: {}, checks: [], editors };
}

beforeEach(() => {
  vi.mocked(fetchProject).mockReset().mockResolvedValue(INFO);
  vi.mocked(fetchBackup).mockReset().mockResolvedValue(BACKUP);
  vi.mocked(getProjectSettings)
    .mockReset()
    .mockResolvedValue({ git: {}, checks: [], editors: ROWS });
});

it("stays null until all three requests settle, then carries them", async () => {
  let answer!: (value: ProjectInfo) => void;
  vi.mocked(fetchProject).mockReturnValue(
    new Promise((resolve) => {
      answer = resolve;
    })
  );
  const { result } = renderHook(() => useProjectSectionData());

  expect(result.current).toBeNull();
  answer(INFO);
  await vi.waitFor(() => expect(result.current).not.toBeNull());
  expect(result.current).toEqual({
    info: INFO,
    backupStatus: BACKUP,
    editors: ROWS,
  });
});

it("gives a failed request its empty value and keeps the others", async () => {
  vi.mocked(fetchProject).mockRejectedValue(new Error("no project"));
  vi.mocked(getProjectSettings).mockRejectedValue(new Error("no settings"));
  const { result } = renderHook(() => useProjectSectionData());

  await vi.waitFor(() => expect(result.current).not.toBeNull());
  expect(result.current).toEqual({
    info: null,
    backupStatus: BACKUP,
    editors: [],
  });
});

it("reads the three again when the project settings change", async () => {
  const { result } = renderHook(() => useProjectSectionData());
  await vi.waitFor(() => expect(result.current).not.toBeNull());

  vi.mocked(getProjectSettings).mockResolvedValue(
    conventions([{ path: "src", editor: "/usr/bin/zed" }])
  );
  act(() => {
    window.dispatchEvent(new Event(PROJECT_SETTINGS_CHANGED));
  });

  await vi.waitFor(() =>
    expect(result.current?.editors).toEqual([
      { path: "src", editor: "/usr/bin/zed" },
    ])
  );
  expect(fetchProject).toHaveBeenCalledTimes(2);
  expect(fetchBackup).toHaveBeenCalledTimes(2);
  expect(getProjectSettings).toHaveBeenCalledTimes(2);
});

it("keeps the previous data on screen while the reload runs", async () => {
  const { result } = renderHook(() => useProjectSectionData());
  await vi.waitFor(() => expect(result.current).not.toBeNull());
  const previous = result.current;

  const slow = deferred<ProjectConventions>();
  vi.mocked(getProjectSettings).mockReturnValue(slow.promise);
  act(() => {
    window.dispatchEvent(new Event(PROJECT_SETTINGS_CHANGED));
  });

  await vi.waitFor(() => expect(getProjectSettings).toHaveBeenCalledTimes(2));
  expect(result.current).toBe(previous);

  slow.resolve(conventions([{ path: "src", editor: "/usr/bin/zed" }]));
  await vi.waitFor(() =>
    expect(result.current?.editors).toEqual([
      { path: "src", editor: "/usr/bin/zed" },
    ])
  );
});

it("lets the last of two close events win", async () => {
  const { result } = renderHook(() => useProjectSectionData());
  await vi.waitFor(() => expect(result.current).not.toBeNull());

  const first = deferred<ProjectConventions>();
  const second = deferred<ProjectConventions>();
  vi.mocked(getProjectSettings)
    .mockReturnValueOnce(first.promise)
    .mockReturnValueOnce(second.promise);
  act(() => {
    window.dispatchEvent(new Event(PROJECT_SETTINGS_CHANGED));
    window.dispatchEvent(new Event(PROJECT_SETTINGS_CHANGED));
  });

  second.resolve(conventions([{ path: "docs", editor: "/usr/bin/zed" }]));
  await vi.waitFor(() =>
    expect(result.current?.editors).toEqual([
      { path: "docs", editor: "/usr/bin/zed" },
    ])
  );

  first.resolve(conventions([{ path: "old", editor: "/usr/bin/code" }]));
  await Promise.resolve();
  await Promise.resolve();
  expect(result.current?.editors).toEqual([
    { path: "docs", editor: "/usr/bin/zed" },
  ]);
});
