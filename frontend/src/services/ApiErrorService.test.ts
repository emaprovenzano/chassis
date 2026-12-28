import { describe, expect, it } from "vitest";
import { ApiError } from "@/api/config/apiClient";
import i18n from "@/libs/lang/i18n";
import { errorText } from "./ApiErrorService";

function coded(code: string, params: Record<string, string> = {}): ApiError {
  return new ApiError(400, "the technical sentence", {
    detail: { code, params, message: "the technical sentence" },
  });
}

describe("errorText with a coded error", () => {
  it("renders the recap from its template, with the names the server sent", () => {
    expect(
      errorText(
        coded("model_not_offered", {
          connection: "OpenCode",
          model: "DeepSeek V4.1 Flash",
        }),
        "fallback"
      )
    ).toBe(
      i18n.t("common:errors.model_not_offered", {
        connection: "OpenCode",
        model: "DeepSeek V4.1 Flash",
      })
    );
  });

  it("shows a generic recap and says the log has the details for an unknown code", () => {
    expect(errorText(coded("something_new"), "fallback")).toBe(
      i18n.t("common:errors.unknown")
    );
  });

  it("shows the generic recap for an error without a code, never the backend's text", () => {
    const plain = new ApiError(400, "plain sentence", {
      detail: "plain sentence",
    });
    expect(errorText(plain, "fallback")).toBe(i18n.t("common:errors.unknown"));
  });

  it("renders the update refusals with the agent's name", () => {
    expect(
      errorText(coded("update_running", { agent: "Claude Code" }), "fallback")
    ).toBe(i18n.t("common:errors.update_running", { agent: "Claude Code" }));
    expect(
      errorText(coded("update_unknown_method", { agent: "Codex" }), "fallback")
    ).toBe(i18n.t("common:errors.update_unknown_method", { agent: "Codex" }));
  });

  it("says the agent is still working when a change has to wait", () => {
    const text = errorText(coded("turn_in_progress"), "fallback");
    expect(text).toBe(i18n.t("common:errors.turn_in_progress"));
    expect(text).not.toBe(i18n.t("common:errors.unknown"));
  });

  it("renders a linked .chassis with the project plan text", () => {
    expect(errorText(coded("META_LINK"), "fallback")).toBe(
      i18n.t("project:planMessages.META_LINK")
    );
  });
});
