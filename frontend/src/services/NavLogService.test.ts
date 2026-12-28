// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";
import { logNav } from "@/services/NavLogService";

afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

describe("logNav", () => {
  it("writes to the console and sends nothing to the server", () => {
    const debug = vi
      .spyOn(console, "debug")
      .mockImplementation(() => undefined);
    const fetchMock = vi.fn();
    vi.stubGlobal("fetch", fetchMock);

    logNav("shell", "goto to=/s/W-1");

    expect(debug).toHaveBeenCalledWith("nav shell: goto to=/s/W-1");
    expect(fetchMock).not.toHaveBeenCalled();
  });
});
