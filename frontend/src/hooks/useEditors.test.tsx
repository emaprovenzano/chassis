// @vitest-environment jsdom
import { renderHook, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("@/services/ProjectsService", () => ({
  fetchAppSettings: vi.fn(),
}));

beforeEach(() => {
  vi.resetModules();
});

async function setup() {
  const { fetchAppSettings } = await import("@/services/ProjectsService");
  const { useEditors } = await import("./useEditors");
  return { fetchAppSettings: vi.mocked(fetchAppSettings), useEditors };
}

describe("useEditors", () => {
  it("a second mount has the value at its first render", async () => {
    const { fetchAppSettings, useEditors } = await setup();
    fetchAppSettings.mockResolvedValue({
      editor: { command: "code", resolved: "/usr/bin/code" },
      editors: [{ command: "code", label: "VS Code", icon: "" }],
    } as never);

    const first = renderHook(() => useEditors());
    await waitFor(() => expect(first.result.current?.command).toBe("code"));
    first.unmount();

    const second = renderHook(() => useEditors());
    expect(second.result.current?.command).toBe("code");
    expect(second.result.current?.editors[0].label).toBe("VS Code");
  });

  it("a failed read is not cached: the next mount reads again", async () => {
    const { fetchAppSettings, useEditors } = await setup();
    fetchAppSettings
      .mockRejectedValueOnce(new Error("boom"))
      .mockResolvedValueOnce({
        editor: { command: "nano", resolved: "/usr/bin/nano" },
        editors: [],
      } as never);

    const first = renderHook(() => useEditors());
    await waitFor(() => expect(first.result.current).toBeNull());
    first.unmount();

    const second = renderHook(() => useEditors());
    await waitFor(() => expect(second.result.current?.command).toBe("nano"));
    expect(fetchAppSettings).toHaveBeenCalledTimes(2);
  });
});
