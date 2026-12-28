import type { AddOptions } from "@/globals/ts/types/ReqInterfaces";
import type {
  AppSettingsData,
  InitPlan,
  ProjectCard,
  TrustItem,
} from "@/globals/ts/types/ResInterfaces";
import {
  apiDelete,
  apiGet,
  apiPatch,
  apiPost,
  apiPut,
} from "./config/apiClient";

export function fetchProjects(): Promise<ProjectCard[]> {
  return apiGet<ProjectCard[]>("/api/projects");
}

export function fetchSuggestions(): Promise<string[]> {
  return apiGet<string[]>("/api/projects/suggestions");
}

/**
 * Open the OS folder dialog (`file`: the backup file one, `.bundle`) on the machine running
 * chassis; `available` false means type the path.
 */
export function chooseFolder(file = false): Promise<{
  available: boolean;
  path: string | null;
}> {
  return apiPost("/api/folder-dialog", { file });
}

export function folderDialogAvailable(): Promise<{ available: boolean }> {
  return apiGet("/api/folder-dialog");
}

export function planInit(path: string, newRepo = false): Promise<InitPlan> {
  return apiPost<InitPlan>("/api/projects/init-plan", {
    path,
    new_repo: newRepo,
  });
}

export function addProject(
  path: string,
  options: AddOptions = {}
): Promise<ProjectCard> {
  return apiPost<ProjectCard>("/api/projects", {
    path,
    allow_broad: options.allowBroad ?? false,
    new_repo: options.newRepo ?? false,
    restore: options.restore,
    confirm: options.confirm ?? false,
    name: options.name,
    copy_confirmed: options.copyConfirmed ?? false,
    git: options.git,
    checks: options.checks,
    trusted: options.trusted,
  });
}

/** What trusting this project would cover, for the confirmation dialog. */
export function fetchTrustItems(id: string): Promise<TrustItem[]> {
  return apiGet<TrustItem[]>(
    `/api/projects/${encodeURIComponent(id)}/trust-items`
  );
}

/** Trusted or Restricted, stored outside the repo; the answer is the card. */
export function setProjectTrust(
  id: string,
  trusted: boolean
): Promise<ProjectCard> {
  return apiPost<ProjectCard>(`/api/projects/${encodeURIComponent(id)}/trust`, {
    trusted,
  });
}

/** The checks as they are now are the accepted ones. */
export function acceptProjectChecks(id: string): Promise<ProjectCard> {
  return apiPost<ProjectCard>(
    `/api/projects/${encodeURIComponent(id)}/checks/accept`,
    {}
  );
}

export function removeProject(id: string): Promise<unknown> {
  return apiDelete(`/api/projects/${encodeURIComponent(id)}`);
}

export function locateProject(id: string, path: string): Promise<ProjectCard> {
  return apiPatch<ProjectCard>(`/api/projects/${encodeURIComponent(id)}`, {
    path,
  });
}

/** Replace a project's memory with a branch of the backup repository (the card comes back). */
export function importMemory(
  id: string,
  branch: string,
  confirm = false
): Promise<ProjectCard> {
  return apiPost<ProjectCard>(
    `/api/projects/${encodeURIComponent(id)}/memory-import`,
    { branch, confirm }
  );
}

export function fetchAppSettings(): Promise<AppSettingsData> {
  return apiGet<AppSettingsData>("/api/app-settings");
}

export function putAppSettings(patch: {
  language?: string;
  user_name?: string;
  /** Kept in the user memory with the name and the language; the browser applies it. */
  theme?: "light" | "dark";
  /** The command the session card opens the project root with. */
  editor?: string;
  /** The first-run onboarding is over. */
  onboarded?: boolean;
  memory?: {
    remote?: string;
    push?: string;
    backup?: string;
    backup_dir?: string;
    extraction?: "on" | "off";
    extraction_connection?: string;
    extraction_model?: string;
  };
  defaults_git?: Record<string, string>;
}): Promise<AppSettingsData> {
  return apiPut<AppSettingsData>("/api/app-settings", patch);
}
