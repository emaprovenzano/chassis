import { describe, expect, it } from "vitest";
import type { ConnectionInfo } from "@/globals/ts/types/ResInterfaces";
import {
  canFork,
  policyOnly,
  connectionCapabilities,
  permissionModesOf,
} from "./ConnectionsCapabilitiesService";

function connection(overrides: Partial<ConnectionInfo> = {}): ConnectionInfo {
  return {
    id: "claude-pro",
    label: "Claude Pro",
    harness: "claude-code",
    harness_label: "Claude Code",
    models: ["opus"],
    available: true,
    reason: null,
    ...overrides,
  };
}

describe("connection capabilities", () => {
  it("falls back to the Claude defaults for an older backend", () => {
    expect(connectionCapabilities(connection())).toEqual({
      fork: true,
      write_guard: "hook",
      resume: true,
      mcp_http: true,
      system_prompt: false,
      modes: [],
      permission_modes: ["default", "acceptEdits", "auto"],
      auto_review: false,
    });
    expect(canFork(connection())).toBe(true);
    expect(policyOnly(connection())).toBe(false);
  });

  it("reads the capabilities the backend sends", () => {
    const acp = connection({
      harness: "opencode",
      harness_label: "OpenCode",
      capabilities: {
        fork: false,
        write_guard: "policy",
        resume: true,
        mcp_http: true,
        system_prompt: false,
        modes: [],
        permission_modes: ["default", "auto"],
        auto_review: false,
      },
    });
    expect(canFork(acp)).toBe(false);
    expect(policyOnly(acp)).toBe(true);
  });

  it("treats a missing provider as Claude too", () => {
    expect(canFork(undefined)).toBe(true);
    expect(policyOnly(null)).toBe(false);
  });

  it("does not call a hook guard a policy", () => {
    const claude = connection({
      capabilities: {
        fork: true,
        write_guard: "hook",
        resume: true,
        mcp_http: true,
        system_prompt: false,
        modes: [],
        permission_modes: ["default"],
        auto_review: false,
      },
    });
    expect(policyOnly(claude)).toBe(false);
  });

  it("offers the permission modes the agent has, or all three when unknown", () => {
    expect(permissionModesOf([], null)).toEqual([
      "default",
      "acceptEdits",
      "auto",
    ]);
    const opencode = connection({
      id: "opencode",
      capabilities: {
        fork: false,
        write_guard: "policy",
        resume: true,
        mcp_http: true,
        system_prompt: false,
        modes: ["build", "plan"],
        permission_modes: ["default", "auto"],
        auto_review: false,
      },
    });
    expect(permissionModesOf([opencode], "opencode")).toEqual([
      "default",
      "auto",
    ]);
  });
});
