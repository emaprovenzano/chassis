import { describe, expect, it } from "vitest";
import {
  permissionModeFrom,
  permissionModeHint,
  permissionModeLabel,
} from "./SessionsPrefsService";

describe("permissionModeFrom", () => {
  it("accepts only the three backend modes", () => {
    expect(permissionModeFrom("default")).toBe("default");
    expect(permissionModeFrom("acceptEdits")).toBe("acceptEdits");
    expect(permissionModeFrom("auto")).toBe("auto");
    expect(permissionModeFrom("plan")).toBe("default");
    expect(permissionModeFrom("bypassPermissions")).toBe("default");
    expect(permissionModeFrom(null)).toBe("default");
    expect(permissionModeFrom(undefined)).toBe("default");
  });
});

describe("permission mode text", () => {
  it("has a label and a hint per mode", () => {
    expect(permissionModeLabel("default")).toBe("Ask");
    expect(permissionModeLabel("acceptEdits")).toBe("Accept edits");
    expect(permissionModeLabel("auto")).toBe("Auto");
    expect(permissionModeHint("auto")).toBe(
      "Never asks: every action runs with your own permissions, even outside the project."
    );
    expect(permissionModeHint("auto", true)).toBe(
      "The agent reviews risky actions by itself and asks you only when it is stopped. Reviews may use some of your plan."
    );
    expect(permissionModeHint("acceptEdits")).toBe(
      "Auto-approve file edits; other commands still ask"
    );
  });
});
