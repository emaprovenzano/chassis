import type {
  ApprovalDecision,
  PermissionMode,
  SessionKind,
} from "@/globals/ts/types/DataInterfaces";
import type {
  ConnectionInfo,
  RunSummary,
} from "@/globals/ts/types/ResInterfaces";
import {
  closeSession as closeSessionRequest,
  interruptSession as interruptRequest,
  reopenSession as reopenRequest,
  resolveApproval as resolveRequest,
  sendMessage as sendRequest,
  setPermissionMode as permissionModeRequest,
  setSessionEffort as effortRequest,
} from "@/api/SessionsApi";
import i18n from "@/libs/lang/i18n";
import {
  takeoverOutcome,
  type TakeoverOutcome,
} from "@/services/RunsExternalService";
import {
  failWithToast,
  errorText,
  guardedOp,
  statusOf,
} from "@/services/ApiErrorService";
import { OpRes, type OpFail } from "@/utils/enums/ActionOps";
import { showWarnToast } from "@/utils/feedback/ToastUtils";
export {
  checkConnection,
  createSession,
  deleteSession,
  emptyTrash,
  endpointModels,
  fetchHarnessUpdates,
  fetchPresets,
  followSession,
  getSessionHistory,
  keyringStatus,
  listConnections,
  listHarnesses,
  listTrash,
  connectionSecretStatus,
  purgeTrash,
  refreshConnectionModels,
  removeConnection,
  restoreTrashed,
  saveConnection,
  setConnectionSecret,
  testEndpoint,
  updateHarness,
} from "@/api/SessionsApi";

/** Send a message into a session; a turn that is still running gets a warning, not an error. */
export async function sendMessage(
  sessionId: string,
  text: string,
  attachments: string[] = []
): Promise<OpRes> {
  try {
    if (attachments.length > 0) {
      await sendRequest(sessionId, text, attachments);
    } else {
      await sendRequest(sessionId, text);
    }
    return OpRes.success;
  } catch (cause) {
    if (statusOf(cause) === 409) {
      showWarnToast(i18n.t("chat:composer.turnStillRunning"));
      return OpRes.fail;
    }
    return failWithToast(cause, i18n.t("chat:composer.couldNotSendThe"));
  }
}

/**
 * The first message of a new session: the server holds the answer until the agent shows
 * something or fails. Only a refused start (502) created no session, so only then the form
 * keeps its message and shows the agent's words; `null` means the session exists.
 */
export async function sendFirstMessage(
  sessionId: string,
  text: string,
  attachments: string[] = []
): Promise<string | null> {
  try {
    if (attachments.length > 0) {
      await sendRequest(sessionId, text, attachments);
    } else {
      await sendRequest(sessionId, text);
    }
    return null;
  } catch (cause) {
    if (statusOf(cause) === 502) {
      return errorText(
        cause,
        i18n.t("home:newSessionForm.theAgentCouldNotStart")
      );
    }
    // Anything else leaves the session there (it opened empty and can be sent again): the old
    // path, with the toast that already said what happened.
    if (statusOf(cause) === 409) {
      showWarnToast(i18n.t("chat:composer.turnStillRunning"));
    } else {
      failWithToast(cause, i18n.t("chat:composer.couldNotSendThe"));
    }
    return null;
  }
}

export function interruptSession(sessionId: string): Promise<OpRes> {
  return guardedOp(
    () => interruptRequest(sessionId),
    i18n.t("chat:composer.couldNotStopThe")
  );
}

export function setPermissionMode(
  sessionId: string,
  mode: PermissionMode
): Promise<OpRes> {
  return guardedOp(
    () => permissionModeRequest(sessionId, mode),
    i18n.t("chat:composer.couldNotChangeThe")
  );
}

export function setSessionEffort(
  sessionId: string,
  effort: string
): Promise<OpRes> {
  return guardedOp(
    () => effortRequest(sessionId, effort),
    i18n.t("chat:composer.couldNotChangeTheEffort")
  );
}

export function closeSession(sessionId: string): Promise<OpRes> {
  return guardedOp(
    () => closeSessionRequest(sessionId),
    i18n.t("chat:sessionMenu.couldNotCloseThe")
  );
}

/** The server no longer knows the request (it stopped meanwhile): the card closes. */
export const APPROVAL_EXPIRED = "expired";

/** Send the user's decision on an approval. */
export async function resolveApproval(
  runId: string,
  approvalId: string,
  decision: ApprovalDecision,
  message?: string
): Promise<OpRes | typeof APPROVAL_EXPIRED> {
  try {
    await resolveRequest(runId, approvalId, decision, message);
    return OpRes.success;
  } catch (cause) {
    if (statusOf(cause) === 404) {
      showWarnToast(i18n.t("chat:approvalDecisions.requestExpiredTheSession"));
      return APPROVAL_EXPIRED;
    }
    return failWithToast(
      cause,
      i18n.t("chat:approvalDecisions.couldNotSendThe")
    );
  }
}

/** Resume a closed session; a terminal that holds it asks for a take-over first. */
export function reopenSession(
  sessionId: string,
  takeover: boolean
): Promise<RunSummary | TakeoverOutcome | OpFail> {
  return takeoverOutcome(
    () => reopenRequest(sessionId, takeover ? { takeover: true } : {}),
    takeover,
    null,
    i18n.t("chat:closedBar.couldNotReopenThe")
  );
}

/** The two kinds a session starts as; ``draft`` is internal to the spec-draft flow. */
export const MODEL_KINDS: readonly SessionKind[] = ["reasoning", "worker"];

export const KIND_LABELS: Record<SessionKind, string> = {
  reasoning: "sessions:sessions.reasoning",
  worker: "common:general.worker",
};

export const KIND_HINTS: Record<SessionKind, string> = {
  reasoning: "sessions:sessions.plansWritesSpecsNever",
  worker: "sessions:sessions.implementsASpecIn",
};

/**
 * The effort values this connection/model offers: the levels the backend probed from
 * the engine itself, for every engine alike; a single "default" when it advertised none.
 */
export function effortOptions(
  connections: ConnectionInfo[],
  connectionId: string,
  model: string
): string[] {
  const connection = connections.find((item) => item.id === connectionId);
  if (!connection) {
    return ["default"];
  }
  const advertised = connection.efforts?.[model] ?? [];
  return advertised.length > 0 ? [...advertised] : ["default"];
}

const EFFORT_ORDER = ["low", "medium", "high", "xhigh", "max"];

/** An effort level in words: the harness's own ``default`` and the known levels translated. */
export function effortLabel(level: string): string {
  return level === "default"
    ? i18n.t("common:general.default")
    : i18n.t(`settings:memorySection.effort_${level}`, { defaultValue: level });
}

/**
 * The value the form starts from: the effort the user set for the connection when the
 * model offers it, else the lowest level on offer, else the first value (``default``).
 */
export function defaultEffort(
  options: string[],
  preferred?: string | null
): string {
  if (preferred && options.includes(preferred)) {
    return preferred;
  }
  return (
    EFFORT_ORDER.find((level) => options.includes(level)) ??
    options[0] ??
    "default"
  );
}

export interface RememberedChoice {
  model: string;
  effort: string;
}

function storageKey(project: string, kind: SessionKind): string {
  return `chassis.start.${project}.${kind}`;
}

/** The last choice for this project and kind; storage may be unavailable, hence the try. */
export function rememberedChoice(
  project: string,
  kind: SessionKind
): RememberedChoice | null {
  try {
    const raw = window.localStorage.getItem(storageKey(project, kind));
    if (!raw) {
      return null;
    }
    const parsed = JSON.parse(raw) as Partial<RememberedChoice>;
    if (typeof parsed.model !== "string" || typeof parsed.effort !== "string") {
      return null;
    }
    return { model: parsed.model, effort: parsed.effort };
  } catch {
    return null;
  }
}

/** Remember the choice; a full or disabled storage must never break the form. */
export function rememberChoice(
  project: string,
  kind: SessionKind,
  choice: RememberedChoice
): void {
  try {
    window.localStorage.setItem(
      storageKey(project, kind),
      JSON.stringify(choice)
    );
  } catch {
    // Best effort, like the draft.
  }
}
