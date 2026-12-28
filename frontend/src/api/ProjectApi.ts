import type { ProjectInfo } from "@/globals/ts/types/ResInterfaces";
import { apiGet, apiPost } from "./config/apiClient";

export function fetchMe(): Promise<{ name: string }> {
  return apiGet<{ name: string }>("/api/me");
}

export function fetchProject(): Promise<ProjectInfo> {
  return apiGet<ProjectInfo>("/api/project");
}

/** The project root in the file manager, or in the editor. */
export function openProjectTarget(
  target: "folder" | "editor"
): Promise<{ opened: string; command?: string }> {
  return apiPost("/api/open", { target });
}

/** One saved folder of the project in its editor. */
export function openProjectEditor(
  path: string
): Promise<{ opened: string; command?: string }> {
  return apiPost("/api/project/open-editor", { path });
}
