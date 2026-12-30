import type { AttachmentInfo } from "@/globals/ts/types/DataInterfaces";
import {
  ApiError,
  apiDelete,
  apiDownload,
  apiPostRaw,
  authReady,
} from "./config/apiClient";
import { projectUrl } from "./config/projectUrl";

/** Upload one file as a raw body: the server stores a draft and returns what it knows. */
export function uploadAttachment(
  file: File,
  name: string
): Promise<AttachmentInfo> {
  return apiPostRaw<AttachmentInfo>(
    `/api/attachments?name=${encodeURIComponent(name)}`,
    file,
    { "Content-Type": "application/octet-stream" }
  );
}

/** Remove a draft that was not sent; an unknown id is still fine. */
export function deleteAttachment(id: string): Promise<void> {
  return apiDelete<void>(`/api/attachments/${encodeURIComponent(id)}`);
}

/** The URL of a draft file (a restored draft's thumbnail). */
export function attachmentUrl(id: string): string {
  return projectUrl(`/api/attachments/${encodeURIComponent(id)}`);
}

/** The URL of a file sent in a message of the session. */
export function sessionAttachmentUrl(sessionId: string, id: string): string {
  return projectUrl(
    `/api/sessions/${encodeURIComponent(sessionId)}/attachments/${encodeURIComponent(id)}`
  );
}

export type DraftAttachmentResult =
  | { state: "ok"; blob: Blob | null }
  | { state: "missing" }
  | { state: "error" };

/** Check that the server still has a draft, reading its bytes only when a thumbnail needs them. */
export async function fetchDraftAttachment(
  id: string,
  wantBlob: boolean
): Promise<DraftAttachmentResult> {
  await authReady();
  let response: Response;
  try {
    response = await fetch(attachmentUrl(id), { credentials: "include" });
  } catch {
    return { state: "error" };
  }
  if (response.status === 404) {
    return { state: "missing" };
  }
  if (!response.ok) {
    return { state: "error" };
  }
  if (!wantBlob) {
    try {
      await response.body?.cancel();
    } catch {
      // The body is already gone: the status is what matters.
    }
    return { state: "ok", blob: null };
  }
  try {
    return { state: "ok", blob: await response.blob() };
  } catch {
    return { state: "error" };
  }
}

/** A sent file's bytes and name, for a download. */
export function downloadAttachment(
  sessionId: string,
  id: string
): Promise<{ blob: Blob; name: string }> {
  return apiDownload(
    `/api/sessions/${encodeURIComponent(sessionId)}/attachments/${encodeURIComponent(id)}`
  );
}

/** A draft file's bytes and name, for the starting page before a session exists. */
export function downloadDraft(
  id: string
): Promise<{ blob: Blob; name: string }> {
  return apiDownload(`/api/attachments/${encodeURIComponent(id)}`);
}

export { ApiError };
