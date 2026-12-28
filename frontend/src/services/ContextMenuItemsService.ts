import type { RunSummary } from "@/globals/ts/types/ResInterfaces";
import { markRunDone } from "@/api/RunsApi";
import {
  archiveSession,
  closeSession,
  deleteSession,
  forkSession,
  pinSession,
  updateSessionTitle,
} from "@/api/SessionsApi";
import i18n from "@/libs/lang/i18n";
import { displayStatus, isActiveStatus } from "./RunsService";

export type ContextMenuAction =
  | "open"
  | "rename"
  | "fork"
  | "close"
  | "archive"
  | "pin"
  | "unpin"
  | "delete"
  | "copy-id"
  | "copy-session-id"
  | "copy-resume"
  | "mark-done"
  | "continue"
  | "view-diff"
  | "export-all"
  | "mark-read";

export interface ContextMenuItem {
  action: ContextMenuAction;
  label: string;
  danger?: boolean;
}

export interface ContextMenuOptions {
  /** Fork is offered only when the connection's engine can fork a session (Claude today). */
  fork?: boolean;
}

/** Menu entries for a run, following the per-kind rules of each session kind. */
export function contextMenuItems(
  run: RunSummary,
  unread = false,
  options: ContextMenuOptions = {}
): ContextMenuItem[] {
  const fork = options.fork ?? true;
  const status = displayStatus(run);

  if (run.kind === "session") {
    const open = isActiveStatus(status);
    return [
      { action: "open", label: i18n.t("sessions:contextMenuItems.open") },
      { action: "rename", label: i18n.t("sessions:contextMenuItems.rename") },
      ...(unread
        ? [
            {
              action: "mark-read" as const,
              label: i18n.t("sessions:contextMenuItems.markAsRead"),
            },
          ]
        : []),
      ...(fork
        ? [
            {
              action: "fork" as const,
              label: i18n.t("sessions:contextMenuItems.fork"),
            },
          ]
        : []),
      run.pinned
        ? { action: "unpin", label: i18n.t("sessions:contextMenuItems.unpin") }
        : {
            action: "pin",
            label: i18n.t("sessions:contextMenuItems.pinKeepFromDeletion"),
          },
      {
        action: "close",
        label: i18n.t(
          open ? "common:general.close" : "sessions:contextMenuItems.markDone"
        ),
      },
      ...(run.archived
        ? []
        : [
            {
              action: "archive" as const,
              label: i18n.t("sessions:contextMenuItems.archive"),
            },
          ]),
      { action: "copy-id", label: i18n.t("common:general.copySessionId") },
      ...(run.pinned
        ? []
        : [
            {
              action: "delete" as const,
              label: i18n.t("sessions:contextMenuItems.delete"),
              danger: true,
            },
          ]),
    ];
  }

  if (run.kind === "external") {
    const items: ContextMenuItem[] = [
      { action: "open", label: i18n.t("sessions:contextMenuItems.open") },
    ];
    if (!run.resumed_as) {
      items.push({
        action: "continue",
        label: i18n.t("sessions:contextMenuItems.continueInChassis"),
      });
    }
    items.push({
      action: "copy-id",
      label: i18n.t("common:general.copySessionId"),
    });
    items.push({
      action: "delete",
      label: i18n.t("sessions:contextMenuItems.hideFromList"),
      danger: true,
    });
    return items;
  }

  const items: ContextMenuItem[] = [
    { action: "open", label: i18n.t("sessions:contextMenuItems.open") },
  ];
  if (run.repo && run.branch) {
    items.push({
      action: "view-diff",
      label: i18n.t("sessions:contextMenuItems.viewDiff"),
    });
  }
  if (status === "error" || status === "lost") {
    items.push({
      action: "mark-done",
      label: i18n.t("sessions:contextMenuItems.markDone"),
    });
  }
  return items;
}

/**
 * Perform one context-menu action against the API contract. Returns the
 * updated/created run for rename and fork; ``null`` for fire-and-forget
 * actions (open is handled by the caller).
 */
export async function runContextAction(
  run: RunSummary,
  action: ContextMenuAction,
  title?: string
): Promise<RunSummary | null> {
  switch (action) {
    case "rename":
      return updateSessionTitle(run.run_id, title ?? "");
    case "fork":
      return forkSession(run.run_id);
    case "close":
      await closeSession(run.run_id);
      return null;
    case "archive":
      return archiveSession(run.run_id);
    case "pin":
      return pinSession(run.run_id, true);
    case "unpin":
      return pinSession(run.run_id, false);
    case "delete":
      await deleteSession(run.run_id);
      return null;
    case "mark-done":
      await markRunDone(run.run_id);
      return null;
    case "copy-id":
      await navigator.clipboard.writeText(run.run_id);
      return null;
    case "copy-session-id":
    case "copy-resume": // handled by SessionMenu
      return null;
    case "open":
    case "continue":
    case "view-diff":
    case "export-all":
    case "mark-read": // local state only: the caller writes the read stamp
      return null;
  }
}
