// @vitest-environment jsdom
import { act, renderHook, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { resetProjectId } from "@/services/RouteService";
import {
  deleteAttachment,
  fetchDraftAttachment,
  uploadAttachment,
} from "@/services/AttachmentsService";
import { showWarnToast } from "@/utils/feedback/ToastUtils";
import { MAX_ATTACHMENT_BYTES, useAttachments } from "./useAttachments";
import type { AttachmentInfo } from "@/globals/ts/types/DataInterfaces";

vi.mock("@/services/AttachmentsService", () => ({
  uploadAttachment: vi.fn(),
  deleteAttachment: vi.fn(),
  fetchDraftAttachment: vi.fn(),
}));

vi.mock("@/utils/feedback/ToastUtils", () => ({
  showWarnToast: vi.fn(),
  showErrorToast: vi.fn(),
  showSuccessToast: vi.fn(),
}));

const mockedUpload = vi.mocked(uploadAttachment);
const mockedDelete = vi.mocked(deleteAttachment);
const mockedFetchDraft = vi.mocked(fetchDraftAttachment);

function info(overrides: Partial<AttachmentInfo> = {}): AttachmentInfo {
  return {
    id: "att-0123456789abcdef",
    name: "pixel.png",
    size: 4,
    mime: "image/png",
    ...overrides,
  };
}

function deferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (cause: unknown) => void;
  const promise = new Promise<T>((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
}

beforeEach(() => {
  window.history.pushState(null, "", "/");
  resetProjectId();
  window.localStorage.clear();
  vi.mocked(showWarnToast).mockClear();
  mockedUpload.mockReset();
  mockedDelete.mockReset().mockResolvedValue(undefined);
  mockedFetchDraft.mockReset();
  let count = 0;
  const url = URL as unknown as {
    createObjectURL: (blob: Blob) => string;
    revokeObjectURL: (value: string) => void;
  };
  url.createObjectURL = vi.fn(() => `blob:preview-${++count}`);
  url.revokeObjectURL = vi.fn();
});

afterEach(() => {
  vi.restoreAllMocks();
});

describe("useAttachments", () => {
  it("uploads an added file, shows it uploading, then keeps it ready in localStorage", async () => {
    const upload = deferred<AttachmentInfo>();
    mockedUpload.mockReturnValue(upload.promise);
    const { result } = renderHook(() => useAttachments("home"));
    const file = new File(["png"], "pixel.png", { type: "image/png" });

    act(() => result.current.add([file]));

    expect(result.current.items).toHaveLength(1);
    expect(result.current.items[0].status).toBe("uploading");
    expect(result.current.uploading).toBe(true);
    expect(result.current.items[0].previewUrl).toMatch(/^blob:/);
    expect(mockedUpload).toHaveBeenCalledWith(file, "pixel.png");

    await act(async () => {
      upload.resolve(info());
      await upload.promise;
    });

    await waitFor(() => expect(result.current.items[0].status).toBe("ready"));
    expect(result.current.uploading).toBe(false);
    expect(result.current.items[0].id).toBe("att-0123456789abcdef");
    const stored = JSON.parse(
      window.localStorage.getItem("chassis.attachments.home") ?? "[]"
    );
    expect(stored).toEqual([
      {
        id: "att-0123456789abcdef",
        name: "pixel.png",
        size: 4,
        mime: "image/png",
      },
    ]);
  });

  it("marks a failed upload and retries it", async () => {
    mockedUpload
      .mockRejectedValueOnce(new Error("boom"))
      .mockResolvedValueOnce(info({ name: "retry.png" }));
    const { result } = renderHook(() => useAttachments("home"));
    const file = new File(["png"], "retry.png", { type: "image/png" });

    act(() => result.current.add([file]));
    await waitFor(() => expect(result.current.items[0]?.status).toBe("failed"));
    expect(result.current.failed).toBe(true);

    act(() => result.current.retry(result.current.items[0].key));

    await waitFor(() => expect(result.current.items[0]?.status).toBe("ready"));
    expect(result.current.failed).toBe(false);
    expect(mockedUpload).toHaveBeenCalledTimes(2);
  });

  it("removes an item, revokes its preview and deletes the draft on the server", async () => {
    mockedUpload.mockResolvedValue(info());
    const { result } = renderHook(() => useAttachments("home"));
    act(() =>
      result.current.add([
        new File(["png"], "pixel.png", { type: "image/png" }),
      ])
    );
    await waitFor(() => expect(result.current.items[0]?.status).toBe("ready"));
    const preview = result.current.items[0].previewUrl as string;

    act(() => result.current.remove(result.current.items[0].key));

    expect(result.current.items).toEqual([]);
    expect(URL.revokeObjectURL).toHaveBeenCalledWith(preview);
    expect(mockedDelete).toHaveBeenCalledWith("att-0123456789abcdef");
    expect(window.localStorage.getItem("chassis.attachments.home")).toBeNull();
  });

  it("restores ready items from localStorage, fetches the thumbnail and drops what is gone", async () => {
    window.localStorage.setItem(
      "chassis.attachments.home",
      JSON.stringify([
        {
          id: "att-0123456789abcdef",
          name: "pixel.png",
          size: 4,
          mime: "image/png",
        },
        {
          id: "att-fedcba9876543210",
          name: "gone.pdf",
          size: 2,
          mime: "application/pdf",
        },
      ])
    );
    const blob = new Blob(["png"], { type: "image/png" });
    mockedFetchDraft.mockImplementation(async (id) =>
      id === "att-0123456789abcdef"
        ? { state: "ok", blob }
        : { state: "missing" }
    );
    const { result } = renderHook(() => useAttachments("home"));

    await waitFor(() => expect(result.current.items).toHaveLength(1));
    expect(result.current.items[0].name).toBe("pixel.png");
    expect(result.current.items[0].previewUrl).toMatch(/^blob:/);
    expect(mockedFetchDraft).toHaveBeenCalledWith("att-0123456789abcdef", true);
    expect(mockedFetchDraft).toHaveBeenCalledWith(
      "att-fedcba9876543210",
      false
    );
    const stored = JSON.parse(
      window.localStorage.getItem("chassis.attachments.home") ?? "[]"
    );
    expect(stored.map((item: { id: string }) => item.id)).toEqual([
      "att-0123456789abcdef",
    ]);
  });

  it("revokes the preview URLs when the component unmounts", async () => {
    mockedUpload.mockResolvedValue(info());
    const { result, unmount } = renderHook(() => useAttachments("home"));
    act(() =>
      result.current.add([
        new File(["png"], "pixel.png", { type: "image/png" }),
      ])
    );
    await waitFor(() => expect(result.current.items[0]?.status).toBe("ready"));
    const preview = result.current.items[0].previewUrl as string;

    unmount();

    expect(URL.revokeObjectURL).toHaveBeenCalledWith(preview);
  });

  it("refuses a file over 2 GB and more than 20 files with a toast", async () => {
    mockedUpload.mockImplementation(() => new Promise(() => undefined));
    const { result } = renderHook(() => useAttachments("home"));
    const big = new File(["x"], "big.bin", {
      type: "application/octet-stream",
    });
    Object.defineProperty(big, "size", { value: MAX_ATTACHMENT_BYTES + 1 });

    act(() => result.current.add([big]));

    expect(result.current.items).toEqual([]);
    expect(showWarnToast).toHaveBeenCalledWith("big.bin is over 2 GB");

    const many = Array.from(
      { length: 21 },
      (_, index) => new File(["x"], `f${index}.txt`, { type: "text/plain" })
    );
    act(() => result.current.add(many));

    expect(result.current.items).toHaveLength(20);
    expect(showWarnToast).toHaveBeenCalledWith("At most 20 files per message");
  });
});
