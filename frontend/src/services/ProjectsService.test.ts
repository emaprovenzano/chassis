// @vitest-environment jsdom
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { ProjectCard } from "@/globals/ts/types/ResInterfaces";
import { addProject as postProject, fetchProjects } from "@/api/ProjectsApi";
import { addProject } from "./ProjectsService";

vi.mock("@/api/HealthApi", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/api/HealthApi")>()),
  authReady: vi.fn().mockResolvedValue(undefined),
}));
vi.mock("@/api/ProjectsApi", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/api/ProjectsApi")>()),
  addProject: vi.fn(),
  fetchProjects: vi.fn(),
}));

const CARD: ProjectCard = {
  available: true,
  id: "app-1",
  name: "app",
  path: "/w/app",
};

beforeEach(() => {
  vi.mocked(postProject).mockReset().mockResolvedValue(CARD);
  vi.mocked(fetchProjects).mockReset().mockResolvedValue([CARD]);
});

describe("addProject", () => {
  it("refreshes the projects list as soon as the project is added", async () => {
    await expect(addProject("/w/app", { newRepo: true })).resolves.toBe(CARD);

    expect(postProject).toHaveBeenCalledWith("/w/app", { newRepo: true });
    expect(fetchProjects).toHaveBeenCalled();
  });

  it("leaves the list alone when the project could not be added", async () => {
    vi.mocked(postProject).mockRejectedValue(new Error("could not add"));

    await expect(addProject("/w/app")).rejects.toThrow("could not add");
    expect(fetchProjects).not.toHaveBeenCalled();
  });
});
