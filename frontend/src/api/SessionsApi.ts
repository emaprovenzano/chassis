import type {
  ApprovalDecision,
  PermissionMode,
  ProviderPreset,
  SessionFollowHandlers,
  SessionStreamMessage,
  HarnessInfo,
  TrashedRun,
} from "@/globals/ts/types/DataInterfaces";
import type {
  CreateSessionRequest,
  ConnectionDraft,
  ReopenRequest,
  SecretRef,
} from "@/globals/ts/types/ReqInterfaces";
import type {
  ApprovalResolved,
  EffortReply,
  HistoryPage,
  PermissionModeReply,
  SessionStatusReply,
  StatusReply,
  KeyringStatus,
  ConnectionCheck,
  ConnectionInfo,
  ConnectionModelsResult,
  ConnectionSecretStatus,
  ConnectionTestResult,
  HarnessUpdate,
  RunSummary,
} from "@/globals/ts/types/ResInterfaces";
import { apiDelete, apiGet, apiPatch, apiPost } from "./config/apiClient";
import { followSocket } from "./FollowApi";

/** One max_tokens 1 request to an endpoint; manual only, the answer is the status. */
export function testEndpoint(body: {
  base_url: string;
  model: string;
  key?: string;
  secret?: SecretRef;
  connection?: string;
}): Promise<ConnectionTestResult> {
  return apiPost<ConnectionTestResult>(
    "/api/connections/test-connection",
    body
  );
}

/** The models an endpoint lists, read with its key (``GET <base>/v1/models``). */
export function endpointModels(body: {
  base_url: string;
  key?: string;
  secret?: SecretRef;
  connection?: string;
}): Promise<ConnectionModelsResult> {
  return apiPost<ConnectionModelsResult>("/api/connections/models", body);
}

export function fetchPresets(): Promise<ProviderPreset[]> {
  return apiGet<ProviderPreset[]>("/api/connections/presets");
}

export function keyringStatus(): Promise<KeyringStatus> {
  return apiGet<KeyringStatus>("/api/connections/keyring");
}

export function connectionSecretStatus(
  connectionId: string
): Promise<ConnectionSecretStatus> {
  return apiGet<ConnectionSecretStatus>(
    `/api/connections/${encodeURIComponent(connectionId)}/secret-status`
  );
}

function sessionPath(sessionId: string, suffix = ""): string {
  return `/api/sessions/${encodeURIComponent(sessionId)}${suffix}`;
}

export function listConnections(): Promise<ConnectionInfo[]> {
  return apiGet<ConnectionInfo[]>("/api/connections");
}

export function listHarnesses(): Promise<HarnessInfo[]> {
  return apiGet<HarnessInfo[]>("/api/harnesses");
}

export function checkConnection(id: string): Promise<ConnectionCheck> {
  return apiPost<ConnectionCheck>("/api/connections/check", { id });
}

export function saveConnection(
  draft: ConnectionDraft
): Promise<ConnectionInfo> {
  return apiPost<ConnectionInfo>("/api/connections", draft);
}

/** Point an existing connection at a new key (the keyring value, or a variable name). */
export function setConnectionSecret(
  id: string,
  body: { secret: SecretRef; key?: string }
): Promise<ConnectionInfo> {
  return apiPost<ConnectionInfo>(
    `/api/connections/${encodeURIComponent(id)}/secret`,
    body
  );
}

export function refreshConnectionModels(id: string): Promise<ConnectionInfo> {
  return apiPost<ConnectionInfo>(
    `/api/connections/${encodeURIComponent(id)}/refresh-models`
  );
}

/** The last update check of the agent CLIs installed here. */
export function fetchHarnessUpdates(): Promise<HarnessUpdate[]> {
  return apiGet<HarnessUpdate[]>("/api/harnesses/updates");
}

/** Start one CLI's updater in the background; the answer says it is running. */
export function updateHarness(id: string): Promise<HarnessUpdate> {
  return apiPost<HarnessUpdate>(
    `/api/harnesses/${encodeURIComponent(id)}/update`
  );
}

export function removeConnection(
  id: string
): Promise<{ id: string; enabled: boolean; keyring_deleted?: boolean }> {
  return apiDelete<{ id: string; enabled: boolean; keyring_deleted?: boolean }>(
    `/api/connections/${encodeURIComponent(id)}`
  );
}

export function createSession(
  request: CreateSessionRequest
): Promise<RunSummary> {
  return apiPost<RunSummary>("/api/sessions", request);
}

export function updateSessionTitle(
  sessionId: string,
  title: string
): Promise<RunSummary> {
  return apiPatch<RunSummary>(sessionPath(sessionId), { title });
}

export function forkSession(sessionId: string): Promise<RunSummary> {
  return apiPost<RunSummary>(sessionPath(sessionId, "/fork"));
}

export function sendMessage(
  sessionId: string,
  text: string,
  attachments: string[] = []
): Promise<StatusReply> {
  const body: { text: string; attachments?: string[] } = { text };
  if (attachments.length > 0) {
    body.attachments = attachments;
  }
  return apiPost<{ status: string }>(sessionPath(sessionId, "/messages"), body);
}

export function interruptSession(sessionId: string): Promise<StatusReply> {
  return apiPost<{ status: string }>(sessionPath(sessionId, "/interrupt"));
}

export function setPermissionMode(
  sessionId: string,
  mode: PermissionMode
): Promise<PermissionModeReply> {
  return apiPost<{ mode: PermissionMode }>(
    sessionPath(sessionId, "/permission-mode"),
    { mode }
  );
}

export function setSessionEffort(
  sessionId: string,
  effort: string
): Promise<EffortReply> {
  return apiPost<{ effort: string }>(sessionPath(sessionId, "/effort"), {
    effort,
  });
}

export function resolveApproval(
  sessionId: string,
  approvalId: string,
  decision: ApprovalDecision,
  message?: string
): Promise<ApprovalResolved> {
  const body: { decision: ApprovalDecision; message?: string } = { decision };
  if (message) {
    body.message = message;
  }
  return apiPost<{ approval_id: string; decision: ApprovalDecision }>(
    sessionPath(sessionId, `/approvals/${encodeURIComponent(approvalId)}`),
    body
  );
}

/** Resume a closed session; 409 ``external_session_live`` when a terminal holds it. */
export function reopenSession(
  sessionId: string,
  request: ReopenRequest = {}
): Promise<RunSummary> {
  return apiPost<RunSummary>(sessionPath(sessionId, "/reopen"), request);
}

export const HISTORY_PAGE_MESSAGES = 20;

export function getSessionHistory(
  sessionId: string,
  before: string | null = null,
  messages = HISTORY_PAGE_MESSAGES
): Promise<HistoryPage> {
  const query = before === null ? "" : `before=${encodeURIComponent(before)}&`;
  return apiGet<HistoryPage>(
    sessionPath(sessionId, `/history?${query}messages=${messages}`)
  );
}

export function closeSession(sessionId: string): Promise<SessionStatusReply> {
  return apiPost<{ status: string; session_id: string }>(
    sessionPath(sessionId, "/close"),
    {}
  );
}

/** Delete into the trash (external sessions are only hidden); project memory is untouched. */
export function deleteSession(sessionId: string): Promise<SessionStatusReply> {
  return apiDelete<{ status: string; session_id: string }>(
    sessionPath(sessionId)
  );
}

export function archiveSession(sessionId: string): Promise<RunSummary> {
  return apiPost<RunSummary>(sessionPath(sessionId, "/archive"), {});
}

export function pinSession(
  sessionId: string,
  pinned: boolean
): Promise<RunSummary> {
  return apiPost<RunSummary>(sessionPath(sessionId, "/pin"), { pinned });
}

export function listTrash(): Promise<TrashedRun[]> {
  return apiGet<TrashedRun[]>("/api/trash");
}

export function restoreTrashed(runId: string): Promise<SessionStatusReply> {
  return apiPost<{ status: string; session_id: string }>(
    `/api/trash/${encodeURIComponent(runId)}/restore`,
    {}
  );
}

/** Delete the chosen runs from the trash for good. */
export function purgeTrash(runIds: string[]): Promise<{ deleted: number }> {
  return apiPost<{ deleted: number }>("/api/trash/purge", { run_ids: runIds });
}

export function emptyTrash(): Promise<{ deleted: number }> {
  return apiDelete<{ deleted: number }>("/api/trash");
}

function isSessionMessage(value: unknown): value is SessionStreamMessage {
  if (value === null || typeof value !== "object") {
    return false;
  }
  const type = (value as { type?: unknown }).type;
  return (
    type === "snapshot" ||
    type === "events" ||
    type === "delta" ||
    type === "approval" ||
    type === "summary"
  );
}

/**
 * Follow a session over its WebSocket with the same reconnect and auth
 * gating as :func:`followRun`. Returns a function that stops following.
 */
export function followSession(
  sessionId: string,
  handlers: SessionFollowHandlers
): () => void {
  return followSocket(`/ws/sessions/${encodeURIComponent(sessionId)}`, {
    onMessage: (value) => {
      if (!isSessionMessage(value)) {
        return;
      }
      if (value.type === "snapshot") {
        handlers.onSnapshot?.(value);
      } else if (value.type === "events") {
        handlers.onEvents?.(value.events);
      } else if (value.type === "delta") {
        handlers.onDelta?.(value.text);
      } else if (value.type === "approval") {
        handlers.onApproval?.(value);
      } else {
        handlers.onSummary?.(value.summary);
      }
    },
    onStateChange: handlers.onStateChange,
  });
}
