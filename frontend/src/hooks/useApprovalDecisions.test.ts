// @vitest-environment jsdom
import { act, renderHook } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { ApiError } from "@/api/config/apiClient";
import { resolveApproval } from "@/api/SessionsApi";
import { showWarnToast } from "@/utils/feedback/ToastUtils";
import { useApprovalDecisions } from "./useApprovalDecisions";

vi.mock("@/api/SessionsApi", async (original) => ({
  ...(await original<typeof import("@/api/SessionsApi")>()),
  resolveApproval: vi.fn(),
}));
vi.mock("@/utils/feedback/ToastUtils", () => ({
  showWarnToast: vi.fn(),
  showErrorToast: vi.fn(),
  showSuccessToast: vi.fn(),
}));

describe("useApprovalDecisions", () => {
  it("closes the card with a readable text when the server no longer knows the request", async () => {
    vi.mocked(resolveApproval).mockRejectedValueOnce(
      new ApiError(404, "ap-00bc36ec", null)
    );
    const dispatch = vi.fn();
    const { result } = renderHook(() => useApprovalDecisions("S-1", dispatch));

    await act(async () => result.current.decide("ap-00bc36ec", "allow"));

    expect(dispatch).toHaveBeenCalledWith({
      type: "expired",
      approvalId: "ap-00bc36ec",
    });
    const texts = vi.mocked(showWarnToast).mock.calls.map((call) => call[0]);
    expect(texts).toContain("Request expired: the session was interrupted.");
    expect(texts.join(" ")).not.toContain("ap-00bc36ec");
  });
});
