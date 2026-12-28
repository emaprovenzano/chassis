import type {
  ProjectConventionsPatch,
  SettingsPatch,
} from "@/globals/ts/types/ReqInterfaces";
import type { EditorOption } from "@/globals/ts/types/DataInterfaces";
import type {
  ProjectConventions,
  Settings,
} from "@/globals/ts/types/ResInterfaces";
import { apiGet, apiPut } from "./config/apiClient";

export function getSettings(): Promise<Settings> {
  return apiGet<Settings>("/api/settings");
}

export function putSettings(settings: SettingsPatch): Promise<Settings> {
  return apiPut<Settings>("/api/settings", settings);
}

export function getProjectSettings(): Promise<ProjectConventions> {
  return apiGet<ProjectConventions>("/api/project-settings");
}

export function putProjectSettings(
  conventions: ProjectConventionsPatch
): Promise<ProjectConventions> {
  return apiPut<ProjectConventions>("/api/project-settings", conventions);
}

/** The editors installed on this machine, detected at this call. */
export function getEditors(): Promise<EditorOption[]> {
  return apiGet<EditorOption[]>("/api/editors");
}
