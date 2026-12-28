// @vitest-environment jsdom
import { beforeEach, describe, expect, it } from "vitest";
import { resetProjectId } from "@/services/RouteService";
import { projectUrl } from "./projectUrl";

describe("projectUrl inside a project tab", () => {
  beforeEach(() => {
    window.history.pushState(null, "", "/p/petclinic-76d3eb/sessions");
    resetProjectId();
  });

  it("keeps the editors route on the server, not under the project", () => {
    expect(projectUrl("/api/editors")).toBe("/api/editors");
  });

  it("aims a project route at the tab's project", () => {
    expect(projectUrl("/api/sessions")).toBe(
      "/api/p/petclinic-76d3eb/sessions"
    );
  });
});
