import type {
  ExternalState,
  MemoryCommit,
  MemoryNote,
  UndoErrorCode,
  UserProposal,
} from "@/globals/ts/types/DataInterfaces";
import type { StagingQuery } from "@/globals/ts/types/ReqInterfaces";
import type {
  BackupPushRow,
  BackupRow,
  BackupStatus,
  FetchResult,
  MemoryFileDetail,
  MemoryListing,
  PushResult,
  RestoreResult,
  SpecEntry,
  SyncOverview,
  UndoResult,
  UserMemoryListing,
} from "@/globals/ts/types/ResInterfaces";
import { ApiError, apiDownload, apiGet, apiPost } from "./config/apiClient";

export function fetchMemory(): Promise<MemoryListing> {
  return apiGet<MemoryListing>("/api/memory");
}

export function fetchMemoryExternal(): Promise<ExternalState> {
  return apiGet<ExternalState>("/api/memory/external");
}

export function fetchUserExternal(): Promise<ExternalState> {
  return apiGet<ExternalState>("/api/user-memory/external");
}

export function fetchMemoryFile(path: string): Promise<MemoryFileDetail> {
  return apiGet<MemoryFileDetail>(
    `/api/memory/file?path=${encodeURIComponent(path)}`
  );
}

export function fetchMemorySpecs(): Promise<SpecEntry[]> {
  return apiGet<SpecEntry[]>("/api/memory/specs");
}

export function fetchMemoryHistory(limit = 50): Promise<MemoryCommit[]> {
  return apiGet<MemoryCommit[]>(`/api/memory/history?limit=${limit}`);
}

const UNDO_CODES: readonly string[] = [
  "not_undoable",
  "already_reverted",
  "dirty",
  "conflict",
];

/** The 409 code of a failed undo, or null when the error is something else. */
export function undoErrorCode(error: unknown): UndoErrorCode | null {
  if (!(error instanceof ApiError) || error.status !== 409) {
    return null;
  }
  const code = (error.body as { code?: unknown } | null)?.code;
  return typeof code === "string" && UNDO_CODES.includes(code)
    ? (code as UndoErrorCode)
    : null;
}

export function undoMemoryCommit(sha: string): Promise<UndoResult> {
  return apiPost<UndoResult>(
    `/api/memory/history/${encodeURIComponent(sha)}/undo`
  );
}

export function fetchStagingNotes(
  query: StagingQuery = {}
): Promise<MemoryNote[]> {
  const params = new URLSearchParams();
  if (query.status) params.set("status", query.status);
  if (query.limit !== undefined) params.set("limit", String(query.limit));
  if (query.before_id !== undefined)
    params.set("before_id", String(query.before_id));
  const qs = params.toString();
  return apiGet<MemoryNote[]>(
    qs ? `/api/memory/staging?${qs}` : "/api/memory/staging"
  );
}

export interface NoteApplied {
  id: number;
  status: string;
  commit: string | null;
}

/** Write a staged note into the memory; `text` / `target` change it first (edit then apply). */
export function applyStagingNote(
  id: number,
  edit: { text?: string; target?: string } = {}
): Promise<NoteApplied> {
  return apiPost<NoteApplied>(`/api/memory/staging/${id}/apply`, edit);
}

export function rejectStagingNote(
  id: number,
  reason?: string
): Promise<{ id: number; status: string }> {
  return apiPost(`/api/memory/staging/${id}/reject`, { reason });
}

/** Apply every pending note of one session; the refused ones come back with their code. */
export function applySessionNotes(
  sessionId: string
): Promise<{ applied: number[]; failed: { id: number; code: string }[] }> {
  return apiPost("/api/memory/staging/apply-session", {
    session_id: sessionId,
  });
}

// -- user memory (global: the person's own repo) ------------------------------------------

export function fetchUserMemory(): Promise<UserMemoryListing> {
  return apiGet<UserMemoryListing>("/api/user-memory");
}

export function fetchUserMemoryFile(path: string): Promise<MemoryFileDetail> {
  return apiGet<MemoryFileDetail>(
    `/api/user-memory/file?path=${encodeURIComponent(path)}`
  );
}

export function fetchUserHistory(limit = 50): Promise<MemoryCommit[]> {
  return apiGet<MemoryCommit[]>(`/api/user-memory/history?limit=${limit}`);
}

export function undoUserCommit(sha: string): Promise<UndoResult> {
  return apiPost<UndoResult>(
    `/api/user-memory/history/${encodeURIComponent(sha)}/undo`
  );
}

export function fetchProposals(): Promise<UserProposal[]> {
  return apiGet<UserProposal[]>("/api/user-memory/proposals");
}

export function confirmProposal(id: number): Promise<unknown> {
  return apiPost(`/api/user-memory/proposals/${id}/confirm`);
}

export function rejectProposal(id: number): Promise<unknown> {
  return apiPost(`/api/user-memory/proposals/${id}/reject`);
}

export function fetchSync(): Promise<SyncOverview> {
  return apiGet<SyncOverview>("/api/memory-sync");
}

/** Fetch the remote (10 s on the server) and count both directions. */
export function fetchRemote(target = "user"): Promise<FetchResult> {
  return apiPost<FetchResult>("/api/memory-sync/fetch", { target });
}

export function pushStore(target: string): Promise<PushResult> {
  return apiPost<PushResult>("/api/memory-sync/push", { target });
}

export function fetchBackup(): Promise<BackupStatus> {
  return apiGet<BackupStatus>("/api/memory-backup");
}

export function pushBackup(): Promise<BackupPushRow[]> {
  return apiPost<BackupPushRow[]>("/api/memory-backup/push");
}

/** Whether the server machine can read the repository at `source` with the user's git login. */
export function checkBackup(
  source: string
): Promise<{ ok: boolean; reason?: string }> {
  return apiPost<{ ok: boolean; reason?: string }>("/api/memory-backup/check", {
    source,
  });
}

/** Whether an SSH key is usable on the server machine (presence only). */
export function fetchSshKey(): Promise<{ present: boolean }> {
  return apiGet<{ present: boolean }>("/api/memory-backup/ssh-key");
}

export function listBackup(source: string): Promise<BackupRow[]> {
  return apiPost<BackupRow[]>("/api/memory-backup/list", { source });
}

export function restoreBackup(
  source: string,
  branches: string[],
  confirm = false
): Promise<RestoreResult> {
  return apiPost<RestoreResult>("/api/memory-backup/restore", {
    source,
    branches,
    confirm,
  });
}

/** The backup file: every memory in one `.bundle`, with the name the server suggests. */
export function downloadBackup(): Promise<{ blob: Blob; name: string }> {
  return apiDownload("/api/memory-backup/export");
}
