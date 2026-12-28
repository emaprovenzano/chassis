import { describe, expect, it } from "vitest";
import { modelSection, modelShownName, shortModel } from "./ModelNameUtils";

/** Display only — the value keeps the full id the agent needs. */
describe("model names", () => {
  it("drops the agent prefix", () => {
    expect(shortModel("opencode-go/deepseek-v4.1-flash")).toBe(
      "deepseek-v4.1-flash"
    );
    expect(shortModel("opus")).toBe("opus");
    expect(shortModel("")).toBe("");
  });

  it("shows the provider's name for the model, else the id without its prefix", () => {
    expect(
      modelShownName("claude-opus-5-5", { "claude-opus-5-5": "Opus 5.5" })
    ).toBe("Opus 5.5");
    expect(modelShownName("opencode-go/kimi-k3")).toBe("kimi-k3");
    expect(
      modelShownName("opencode-go/ds", {
        "opencode-go/ds": "opencode-go/DeepSeek V4.1 Flash 1017",
      })
    ).toBe("DeepSeek V4.1 Flash 1017");
  });
});

describe("modelSection", () => {
  const connections = [
    {
      id: "opencode",
      model_sections: { "opencode-go/glm-5.4": "OpenCode Go" },
    },
    { id: "claude-pro" },
  ];

  it("names the section its agent files the model under", () => {
    expect(modelSection(connections, "opencode", "opencode-go/glm-5.4")).toBe(
      "OpenCode Go"
    );
  });

  it("is null when the connection, the model or the section is not known", () => {
    expect(modelSection(connections, "claude-pro", "opus")).toBeNull();
    expect(modelSection(connections, "opencode", "zen/kimi-k3")).toBeNull();
    expect(modelSection(connections, null, "opus")).toBeNull();
  });
});
