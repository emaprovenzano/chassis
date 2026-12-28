import { describe, expect, it } from "vitest";
import type { ConnectionInfo } from "@/globals/ts/types/ResInterfaces";
import {
  buildModelOptions,
  connectionModelSelect,
  firstChoice,
  modelPickerOptions,
  offeredModels,
  pickModel,
  type ModelOption,
} from "./ConnectionsModelOptionsService";

const options: ModelOption[] = [
  { value: "a|x", label: "A · x" },
  { value: "b|y", label: "B · y" },
];

describe("pickModel", () => {
  it("prefers an offered override, then the role default, then the first option", () => {
    expect(pickModel(options, "b|y", "a|x")).toBe("b|y");
    expect(pickModel(options, "gone|z", "b|y")).toBe("b|y");
    expect(pickModel(options, null, "gone|z")).toBe("a|x");
    expect(pickModel([], null, "")).toBe("");
  });
});

describe("buildModelOptions", () => {
  function connection(overrides: Partial<ConnectionInfo> = {}): ConnectionInfo {
    return {
      id: "a",
      label: "A",
      harness: "claude-code",
      harness_label: "Claude Code",
      models: ["x"],
      available: true,
      reason: null,
      ...overrides,
    };
  }

  it("offers every model of an available provider and skips unavailable ones", () => {
    const options = buildModelOptions([
      connection(),
      connection({ id: "b", label: "B", available: false }),
    ]);
    expect(options).toEqual([{ value: "a|x", label: "A · x" }]);
  });

  it("offers the agent default when an ACP provider lists no models", () => {
    const options = buildModelOptions([
      connection({
        id: "opencode",
        label: "OpenCode",
        harness: "opencode",
        harness_label: "OpenCode",
        models: [],
      }),
    ]);
    expect(options).toEqual([
      { value: "opencode|", label: "OpenCode · the harness decides" },
    ]);
  });
});

describe("offeredModels", () => {
  function connection(overrides: Partial<ConnectionInfo> = {}): ConnectionInfo {
    return {
      id: "a",
      label: "A",
      harness: "claude-code",
      harness_label: "Claude Code",
      models: ["kept", "gone"],
      offered_models: ["kept", "fresh"],
      available: true,
      reason: null,
      ...overrides,
    };
  }

  it("keeps the enabled models the agent still lists", () => {
    expect(buildModelOptions([connection()])).toEqual([
      { value: "a|kept", label: "A · kept" },
    ]);
  });

  it("offers everything the agent lists when none of the enabled models is offered", () => {
    expect(
      buildModelOptions([
        connection({ models: ["gone"], offered_models: ["fresh"] }),
      ])
    ).toEqual([{ value: "a|fresh", label: "A · fresh" }]);
  });

  it("keeps the connection's own list when the agent was never asked", () => {
    expect(buildModelOptions([connection({ offered_models: null })])).toEqual([
      { value: "a|kept", label: "A · kept" },
      { value: "a|gone", label: "A · gone" },
    ]);
  });

  it("keeps the agent's own order, not the saved one", () => {
    const ordered = connection({
      models: ["gone", "second", "first"],
      offered_models: ["first", "second"],
    });
    expect(offeredModels(ordered)).toEqual(["first", "second"]);
    expect(modelPickerOptions(ordered).map((option) => option.value)).toEqual([
      "first",
      "second",
    ]);
  });
});

describe("firstChoice", () => {
  function connection(overrides: Partial<ConnectionInfo> = {}): ConnectionInfo {
    return {
      id: "a",
      label: "A",
      harness: "claude-code",
      harness_label: "Claude Code",
      models: ["x", "y"],
      available: true,
      reason: null,
      ...overrides,
    };
  }

  it("takes the first enabled model of the first available provider", () => {
    expect(
      firstChoice([
        connection({ id: "off", label: "Off", available: false }),
        connection({ id: "b", label: "B" }),
      ])
    ).toBe("b|x");
  });

  it("takes the default model the user set for the provider, when it is enabled", () => {
    expect(firstChoice([connection({ default_model: "y" })])).toBe("a|y");
    // a default that is no longer enabled is ignored
    expect(firstChoice([connection({ default_model: "gone" })])).toBe("a|x");
  });

  it("is empty when no provider can start a session", () => {
    expect(firstChoice([connection({ available: false })])).toBe("");
    expect(firstChoice([])).toBe("");
  });

  it("keeps an ACP agent with no known model on its own default", () => {
    expect(firstChoice([connection({ id: "opencode", models: [] })])).toBe(
      "opencode|"
    );
  });
});

describe("connectionModelSelect", () => {
  const opencode: ConnectionInfo = {
    id: "opencode",
    label: "OpenCode",
    harness: "opencode",
    harness_label: "OpenCode",
    models: ["opencode-go/kimi-k3", "zen/glm-5"],
    available: true,
    reason: null,
    model_labels: { "zen/glm-5": "GLM 5" },
  };

  it("names the models without their provider prefix", () => {
    const options = buildModelOptions([opencode]);
    const select = connectionModelSelect(options, opencode, "default");
    expect(
      select.options.map((option) => [option.value, option.label])
    ).toEqual([
      ["opencode|opencode-go/kimi-k3", "kimi-k3"],
      ["opencode|zen/glm-5", "GLM 5"],
    ]);
  });

  it("files each model under its agent's section", () => {
    const grouped: ConnectionInfo = {
      ...opencode,
      models: ["opencode-go/glm-5.4", "opencode-go/ds", "opencode/kimi-k3"],
      model_sections: {
        "opencode-go/glm-5.4": "OpenCode Go",
        "opencode-go/ds": "OpenCode Go",
        "opencode/kimi-k3": "ada / OpenCode",
      },
    };
    const options = buildModelOptions([grouped]);
    const select = connectionModelSelect(options, grouped, "default");
    expect(select.options.map((option) => option.group)).toEqual([
      "OpenCode Go",
      "OpenCode Go",
      "ada / OpenCode",
    ]);
  });
});

describe("modelPickerOptions", () => {
  const opencode: ConnectionInfo = {
    id: "opencode",
    label: "OpenCode",
    harness: "opencode",
    harness_label: "OpenCode",
    models: ["opencode-go/glm-5.4", "opencode/kimi-k3"],
    available: true,
    reason: null,
    model_labels: { "opencode-go/glm-5.4": "GLM-5.4" },
    model_sections: {
      "opencode-go/glm-5.4": "OpenCode Go",
      "opencode/kimi-k3": "Free",
    },
  };

  it("names each model by its own label and files it under its section", () => {
    expect(modelPickerOptions(opencode)).toEqual([
      { value: "opencode-go/glm-5.4", label: "GLM-5.4", group: "OpenCode Go" },
      { value: "opencode/kimi-k3", label: "kimi-k3", group: "Free" },
    ]);
  });

  it("takes a subset in the order given", () => {
    expect(
      modelPickerOptions(opencode, ["opencode/kimi-k3"]).map(
        (option) => option.value
      )
    ).toEqual(["opencode/kimi-k3"]);
  });
});
