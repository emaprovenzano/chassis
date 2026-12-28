import type {
  AlwaysScope,
  ApprovalDecision,
  ApprovalInfo,
  ChassisEvent,
  PermissionOption,
  ToolCallUpdate,
  ToolView,
} from "@/globals/ts/types/DataInterfaces";

/** ``resolved`` is used when a resolution event carries an unknown decision. */
export type ApprovalResolution = ApprovalDecision | "resolved" | "expired";

export interface ApprovalCardState extends ApprovalInfo {
  /** ACP payload of the request, when the event is still in the loaded window. */
  toolCall: ToolCallUpdate | null;
  /** The options the agent offered; Claude translates three, so the card stays as it was. */
  options: PermissionOption[];
  /** What "Always allow" covers; null when the request does not offer it. */
  alwaysScope: AlwaysScope | null;
  /** The chassis view of the call; null when the request carried no call. */
  view: ToolView | null;
  decision: ApprovalResolution | null;
  /** Seen only in a replayed log, never pending on the server: it cannot be answered. */
  stale?: boolean;
}

export type ApprovalAction =
  | { type: "snapshot"; approvals: ApprovalInfo[] }
  | { type: "approval"; approval: ApprovalInfo }
  /** ``replay``: the events are the stored log, not live: the server snapshot decides what is pending. */
  | { type: "events"; events: ChassisEvent[]; replay?: boolean }
  | { type: "expired"; approvalId: string }
  | { type: "resolved"; approvalId: string; decision: ApprovalDecision };

const DECISIONS: ReadonlySet<string> = new Set<ApprovalDecision>([
  "allow",
  "deny",
  "allow_always",
]);

/** The decision a permission option stands for. */
export function decisionForOption(
  option: PermissionOption
): ApprovalDecision | "resolved" {
  if (option.kind === "allow_once") {
    return "allow";
  }
  if (option.kind === "allow_always") {
    return "allow_always";
  }
  if (option.kind === "reject_once" || option.kind === "reject_always") {
    return "deny";
  }
  return "resolved";
}

/** The decision named by a resolved permission outcome (chassis uses the decision as optionId). */
export function decisionForOptionId(
  optionId: string | null | undefined
): ApprovalResolution {
  return optionId && DECISIONS.has(optionId)
    ? (optionId as ApprovalDecision)
    : "resolved";
}

function inputRecord(value: unknown): Record<string, unknown> | null {
  return value !== null && typeof value === "object" && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : null;
}

function infoFromRequest(event: ChassisEvent): ApprovalCardState | null {
  const permission = event.permission;
  if (!permission) {
    return null;
  }
  const call = permission.toolCall ?? null;
  return {
    approval_id: permission.approval_id,
    tool_name: call?.name ?? call?.title ?? "tool",
    input: inputRecord(call?.rawInput),
    tool_use_id: call?.toolCallId ?? null,
    created_at: event.ts ?? "",
    toolCall: call,
    options: permission.options ?? [],
    alwaysScope: permission.alwaysScope ?? null,
    view: permission.view ?? null,
    decision: null,
  };
}

function resolveCard(
  state: ApprovalCardState[],
  approvalId: string,
  decision: ApprovalResolution
): ApprovalCardState[] {
  let changed = false;
  const next = state.map((card) => {
    // A resolution is final, except the provisional "resolved" of a stale card (a request that a
    // replay found with no answer yet): the real decision, read later in the log, replaces it.
    const provisional =
      card.stale === true &&
      card.decision === "resolved" &&
      decision !== "resolved";
    if (
      card.approval_id !== approvalId ||
      (card.decision !== null && !provisional)
    ) {
      return card;
    }
    changed = true;
    return { ...card, decision };
  });
  return changed ? next : state;
}

function upsertPending(
  state: ApprovalCardState[],
  info: ApprovalInfo & {
    toolCall?: ToolCallUpdate | null;
    options?: PermissionOption[];
    alwaysScope?: AlwaysScope | null;
    view?: ToolView | null;
  },
  live = false
): ApprovalCardState[] {
  const index = state.findIndex(
    (card) => card.approval_id === info.approval_id
  );
  if (index < 0) {
    return [
      ...state,
      {
        ...info,
        toolCall: info.toolCall ?? null,
        options: info.options ?? [],
        alwaysScope: info.alwaysScope ?? null,
        view: info.view ?? null,
        decision: null,
      },
    ];
  }
  const existing = state[index];
  // A resolution is final: a late or replayed approval message must not reopen it. Only the
  // server's own message or snapshot revives a card that a replay had marked stale.
  if (existing.decision !== null && !(existing.stale && live)) {
    return state;
  }
  const next = state.slice();
  next[index] = {
    ...existing,
    ...info,
    toolCall: info.toolCall ?? existing.toolCall,
    options: info.options?.length ? info.options : existing.options,
    alwaysScope: info.alwaysScope ?? existing.alwaysScope,
    view: info.view ?? existing.view,
    decision: null,
    stale: false,
  };
  return next;
}

/**
 * Merge snapshot approvals, live approval messages, ``permission_request`` events and
 * ``permission_resolved`` events into one card per ``approval_id``. Pending cards collapse in
 * place once resolved; resolved cards are kept for the rest of the session.
 */
export function approvalsReducer(
  state: ApprovalCardState[],
  action: ApprovalAction
): ApprovalCardState[] {
  switch (action.type) {
    case "snapshot": {
      const pending = new Set(action.approvals.map((info) => info.approval_id));
      // The snapshot is authoritative for what is pending right now: anything
      // we believed pending and it omits was resolved while we were away.
      let next = state.map((card) =>
        card.decision === null && !pending.has(card.approval_id)
          ? { ...card, decision: "resolved" as const }
          : card
      );
      for (const info of action.approvals) {
        next = upsertPending(next, info, true);
      }
      return next;
    }
    case "approval":
      return upsertPending(state, action.approval, true);
    case "events": {
      let next = state;
      for (const event of action.events) {
        if (event.type === "permission_request") {
          const info = infoFromRequest(event);
          if (info) {
            const known = next.some(
              (card) => card.approval_id === info.approval_id
            );
            // From the stored log a request is pending only if the server says so (its snapshot
            // came first): any other one is a card nobody can answer.
            next =
              action.replay && !known
                ? [...next, { ...info, decision: "resolved", stale: true }]
                : upsertPending(next, info);
          }
          continue;
        }
        if (event.type !== "permission_resolved" || !event.permission) {
          continue;
        }
        const outcome = event.permission.outcome;
        const decision: ApprovalResolution =
          outcome?.outcome === "selected"
            ? decisionForOptionId(outcome.optionId)
            : "resolved";
        next = resolveCard(next, event.permission.approval_id, decision);
      }
      return next;
    }
    case "resolved":
      return resolveCard(state, action.approvalId, action.decision);
    case "expired":
      return resolveCard(state, action.approvalId, "expired");
  }
}
