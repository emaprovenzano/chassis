// @vitest-environment jsdom
import { afterEach, describe, expect, it } from "vitest";
import { projectUrl } from "@/api/config/projectUrl";
import {
  currentProjectId,
  joinPath,
  resetProjectId,
  splitPath,
} from "./RouteService";

afterEach(() => {
  window.history.pushState(null, "", "/");
  resetProjectId();
});

describe("path helpers", () => {
  it("splits a project path from the in-project route", () => {
    expect(splitPath("/p/alpha-1a2b3c/s/run1?tab=files")).toEqual({
      projectId: "alpha-1a2b3c",
      path: "/s/run1?tab=files",
    });
    expect(splitPath("/p/alpha-1a2b3c")).toEqual({
      projectId: "alpha-1a2b3c",
      path: "/",
    });
    expect(splitPath("/p/a/file/x/y.ts")).toEqual({
      projectId: "a",
      path: "/file/x/y.ts",
    });
  });

  it("is the home outside a project", () => {
    expect(splitPath("")).toEqual({ projectId: null, path: "/" });
    expect(splitPath("/")).toEqual({ projectId: null, path: "/" });
    expect(splitPath("/s/run1")).toEqual({
      projectId: null,
      path: "/s/run1",
    });
  });

  it("joins back", () => {
    for (const path of [
      "/",
      "/s/run1",
      "/file/a/b.ts?tab=files&rp=1",
      "/todo",
    ]) {
      expect(splitPath(joinPath("p-1", path))).toEqual({
        projectId: "p-1",
        path,
      });
    }
    expect(joinPath(null, "/s/x")).toBe("/s/x");
    expect(joinPath("p-1", "/")).toBe("/p/p-1");
  });
});

describe("projectUrl", () => {
  it("leaves paths alone on the home", () => {
    expect(projectUrl("/api/runs")).toBe("/api/runs");
  });

  it("routes project calls and sockets through the project, global ones not", () => {
    window.history.pushState(null, "", "/p/alpha-1a2b3c/s/x");
    resetProjectId();
    expect(currentProjectId()).toBe("alpha-1a2b3c");
    expect(projectUrl("/api/runs?x=1")).toBe("/api/p/alpha-1a2b3c/runs?x=1");
    expect(projectUrl("/ws/runs/r1")).toBe("/ws/p/alpha-1a2b3c/runs/r1");
    expect(projectUrl("/api/memory")).toBe("/api/p/alpha-1a2b3c/memory"); // not the global /api/me
    expect(projectUrl("/api/memory/staging?status=pending")).toBe(
      "/api/p/alpha-1a2b3c/memory/staging?status=pending"
    );
    expect(projectUrl("/api/memory-backup")).toBe("/api/memory-backup");
    expect(projectUrl("/api/memory-backup/list")).toBe(
      "/api/memory-backup/list"
    );
    expect(projectUrl("/api/user-memory/file?path=x")).toBe(
      "/api/user-memory/file?path=x"
    );
    for (const global of [
      "/api/projects",
      "/api/events",
      "/api/me",
      "/api/health",
      "/api/app-settings",
      "/api/server/shutdown",
    ]) {
      expect(projectUrl(global)).toBe(global);
    }
  });
});
