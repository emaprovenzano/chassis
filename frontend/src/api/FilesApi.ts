import type { RepoInfo } from "@/globals/ts/types/DataInterfaces";
import type {
  BranchesResponse,
  DiffResponse,
  FileContent,
  PathsResponse,
  TreeResponse,
} from "@/globals/ts/types/ResInterfaces";
import { apiGet, apiPut } from "./config/apiClient";

export function fetchTree(path: string): Promise<TreeResponse> {
  return apiGet<TreeResponse>(
    `/api/files/tree?path=${encodeURIComponent(path)}`
  );
}

export function fetchRepos(): Promise<RepoInfo[]> {
  return apiGet<RepoInfo[]>("/api/files/repos");
}

export function fetchFileContent(path: string): Promise<FileContent> {
  return apiGet<FileContent>(
    `/api/files/content?path=${encodeURIComponent(path)}`
  );
}

export function fetchFilePaths(): Promise<PathsResponse> {
  return apiGet<PathsResponse>("/api/files/paths");
}

export function fetchBranches(repo: string): Promise<BranchesResponse> {
  return apiGet<BranchesResponse>(
    `/api/files/branches?repo=${encodeURIComponent(repo)}`
  );
}

/** ``base...head`` when *head* is set, otherwise the working tree against HEAD. */
export function fetchDiff(
  repo: string,
  base: string,
  head: string
): Promise<DiffResponse> {
  const query = new URLSearchParams({ repo, base });
  if (head) {
    query.set("head", head);
  }
  return apiGet<DiffResponse>(`/api/files/diff?${query.toString()}`);
}

export function saveFileContent(
  path: string,
  text: string,
  baseSha256: string
): Promise<FileContent> {
  return apiPut<FileContent>("/api/files/content", {
    path,
    text,
    base_sha256: baseSha256,
  });
}
