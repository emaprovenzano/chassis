// @vitest-environment jsdom
import { act, renderHook, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "@/api/config/apiClient";
import type { Channel } from "@/globals/ts/types/ResInterfaces";
import { listChannels } from "@/services/ChannelsService";
import { useChannels } from "./useChannels";

vi.mock("@/services/ChannelsService", () => ({
  listChannels: vi.fn(),
}));

const CHANNEL: Channel = {
  id: "ch-1",
  status: "open",
  members: [
    {
      id: "S-1",
      title: "Lead",
      kind: "reasoning",
      project: null,
      project_name: null,
    },
    {
      id: "S-2",
      title: "Worker",
      kind: "worker",
      project: null,
      project_name: null,
    },
  ],
  pending: 0,
  auto_messages: 0,
  loop_limit: 20,
  opened_by: "S-1",
  created_at: "2026-12-01T10:00:00Z",
  updated_at: "2026-12-01T10:00:00Z",
  last_message_at: null,
};

beforeEach(() => {
  vi.mocked(listChannels).mockReset();
});

describe("useChannels", () => {
  it("keeps the project's channels working when the projects list answers 404", async () => {
    vi.mocked(listChannels).mockImplementation((_session, scope) =>
      scope === "projects"
        ? Promise.reject(new ApiError(404, "not available", { detail: "no" }))
        : Promise.resolve([CHANNEL])
    );

    const { result } = renderHook(() => useChannels(0));

    await waitFor(() => expect(result.current.channels).toEqual([CHANNEL]));
    await waitFor(() =>
      expect(listChannels).toHaveBeenCalledWith(null, "projects")
    );
    expect(result.current.projectChannels).toEqual([]);
    expect(result.current.error).toBeNull();
  });

  it("loads the channels with other projects beside the project's ones", async () => {
    const other: Channel = { ...CHANNEL, id: "cx-1" };
    vi.mocked(listChannels).mockImplementation((_session, scope) =>
      Promise.resolve(scope === "projects" ? [other] : [CHANNEL])
    );

    const { result } = renderHook(() => useChannels(0));

    await waitFor(() => expect(result.current.channels).toEqual([CHANNEL]));
    await waitFor(() =>
      expect(result.current.projectChannels).toEqual([other])
    );
    expect(result.current.error).toBeNull();
  });

  it("never lets a slower old answer replace a newer one", async () => {
    let releaseOld: (next: Channel[]) => void = () => undefined;
    let call = 0;
    vi.mocked(listChannels).mockImplementation((_session, scope) => {
      if (scope === "projects") {
        return Promise.resolve([]);
      }
      call += 1;
      if (call === 1) {
        return new Promise<Channel[]>((resolve) => {
          releaseOld = resolve;
        });
      }
      return Promise.resolve([{ ...CHANNEL, id: "ch-new" }]);
    });

    const { result, rerender } = renderHook(({ key }) => useChannels(key), {
      initialProps: { key: 0 },
    });
    rerender({ key: 1 });
    await waitFor(() =>
      expect(result.current.channels.map((item) => item.id)).toEqual(["ch-new"])
    );

    await act(async () => releaseOld([{ ...CHANNEL, id: "ch-old" }]));
    expect(result.current.channels.map((item) => item.id)).toEqual(["ch-new"]);
  });
});
