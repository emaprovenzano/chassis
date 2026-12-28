import type { MemoryScope } from "@/globals/ts/types/DataInterfaces";
import {
  applySessionNotes as applySessionRequest,
  applyStagingNote as applyRequest,
  rejectStagingNote as rejectRequest,
} from "@/api/MemoryApi";
import i18n from "@/libs/lang/i18n";
import { bodyOf, errorText } from "@/services/ApiErrorService";
import { OpRes } from "@/utils/enums/ActionOps";
import { showErrorToast, showSuccessToast } from "@/utils/feedback/ToastUtils";
export {
  checkBackup,
  downloadBackup,
  fetchSshKey,
  confirmProposal,
  fetchBackup,
  fetchMemory,
  fetchMemoryExternal,
  fetchMemoryFile,
  fetchMemoryHistory,
  fetchMemorySpecs,
  fetchProposals,
  fetchRemote,
  fetchStagingNotes,
  fetchSync,
  fetchUserExternal,
  fetchUserHistory,
  fetchUserMemory,
  fetchUserMemoryFile,
  listBackup,
  pushBackup,
  pushStore,
  rejectProposal,
  restoreBackup,
  undoErrorCode,
  undoMemoryCommit,
  undoUserCommit,
} from "@/api/MemoryApi";

/** User files are addressed as `user:<path>` in the UI, so they never clash with a project file. */
export const USER_PREFIX = "user:";

export function scopeOf(path: string): MemoryScope {
  return path.startsWith(USER_PREFIX) ? "user" : "project";
}

/** The path inside its own store. */
export function storePath(path: string): string {
  return path.startsWith(USER_PREFIX) ? path.slice(USER_PREFIX.length) : path;
}

/** What the server said no for: its `detail` code (a note that no longer applies), or its message. */
function reviewCode(cause: unknown): string {
  const detail = bodyOf<{ detail?: unknown }>(cause)?.detail;
  return typeof detail === "string" ? detail : errorText(cause, "error");
}

/** A review action on notes: `OpRes.success`, or `OpRes.fail` after a toast with the server's code. */
async function review(call: () => Promise<unknown>): Promise<OpRes> {
  try {
    await call();
    return OpRes.success;
  } catch (cause) {
    showErrorToast(
      i18n.t("memory:queueView.actionFailed", { code: reviewCode(cause) })
    );
    return OpRes.fail;
  }
}

export const applyStagingNote = (...args: Parameters<typeof applyRequest>) =>
  review(() => applyRequest(...args));

export const rejectStagingNote = (...args: Parameters<typeof rejectRequest>) =>
  review(() => rejectRequest(...args));

export const applySessionNotes = (
  ...args: Parameters<typeof applySessionRequest>
) => review(() => applySessionRequest(...args));

/** A memory commit was undone. */
export function notifyUndone(): void {
  showSuccessToast(i18n.t("memory:historyView.undone"));
}
