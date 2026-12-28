import { useState, type ReactNode } from "react";
import { useTranslation } from "react-i18next";
import type { RunSummary } from "@/globals/ts/types/ResInterfaces";
import ConfirmDialog from "@/components/ui/confirmDialog/ConfirmDialog";
import {
  runContextAction,
  type ContextMenuAction,
} from "@/services/ContextMenuItemsService";
import { failWithToast } from "@/services/ApiErrorService";
import { runTitle } from "@/services/RunsService";
import { markTurnRead } from "@/services/RunsTurnReadService";

export interface RunActionsOptions {
  /** Re-fetch the run list right after an action. */
  onRefreshRuns?: () => void | Promise<void>;
  /** Sessions were deleted or hidden: drop the selection if it was one of them. */
  onDeleted?: (runIds: string[]) => void;
  /** Where focus goes when a confirmation closes. */
  returnFocus?: () => HTMLElement | null;
}

/**
 * What a session's menu entries do, shared by the sidebar menu and the chat header menu: rename in
 * place, mark read, and the actions of `runContextAction`, with a confirmation for close and delete.
 * The caller handles the entries that depend on its view (open, continue, view diff, extras).
 */
export function useRunActions({
  onRefreshRuns,
  onDeleted,
  returnFocus,
}: RunActionsOptions) {
  const { t } = useTranslation("sessions");
  const [pending, setPending] = useState<{
    run: RunSummary;
    action: ContextMenuAction;
  } | null>(null);
  const [renamingId, setRenamingId] = useState<string | null>(null);
  const [renameValue, setRenameValue] = useState("");

  /** A failed action has no form to show it in: one toast, with the action's own words (the server's text is not shown). */
  function fail(fallback: string) {
    failWithToast(null, fallback);
  }

  function startRename(run: RunSummary) {
    setRenamingId(run.run_id);
    setRenameValue(runTitle(run));
  }

  async function commitRename(run: RunSummary) {
    const title = renameValue.trim();
    setRenamingId(null);
    if (!title || title === runTitle(run)) {
      return;
    }
    try {
      await runContextAction(run, "rename", title);
      await onRefreshRuns?.();
    } catch {
      fail(t("sessionsPanel.couldNotRenameThe"));
    }
  }

  function confirmCopy(run: RunSummary, action: ContextMenuAction) {
    if (action === "close") {
      return {
        title: t("sessionsPanel.closeTitle", { title: runTitle(run) }),
        body: t("sessionsPanel.theSessionWillBe"),
        confirmLabel: t("common:general.close"),
      };
    }
    if (action === "delete") {
      return run.kind === "external"
        ? {
            title: t("sessionsPanel.hideTitle", {
              title: runTitle(run),
            }),
            body: t("sessionsPanel.itDisappearsFromThe"),
            confirmLabel: t("sessionsPanel.hide"),
          }
        : {
            title: t("sessionsPanel.deleteTitle", {
              title: runTitle(run),
            }),
            body: t("sessionsPanel.itMovesToThe"),
            confirmLabel: t("shared.delete"),
          };
    }
    return null;
  }

  async function perform(target: RunSummary, action: ContextMenuAction) {
    try {
      await runContextAction(target, action);
      if (action === "delete") {
        onDeleted?.([target.run_id]);
      }
      await onRefreshRuns?.();
    } catch {
      fail(
        t(
          action === "archive"
            ? "sessionsPanel.archiveInTurn"
            : "sessionsPanel.couldNotCompleteThe"
        )
      );
    }
  }

  /** Run an entry of the session menu that does not depend on the view. */
  async function handle(target: RunSummary, action: ContextMenuAction) {
    if (action === "mark-read") {
      markTurnRead(target); // local only: no request, the row just stops asking
      return;
    }
    if (action === "rename") {
      startRename(target);
      return;
    }
    if (confirmCopy(target, action)) {
      setPending({ run: target, action });
      return;
    }
    await perform(target, action);
  }

  const dialog: ReactNode = pending && (
    <ConfirmDialog
      {...confirmCopy(pending.run, pending.action)!}
      danger
      returnFocus={returnFocus}
      onCancel={() => setPending(null)}
      onConfirm={() => {
        const { run, action } = pending;
        setPending(null);
        void perform(run, action);
      }}
    />
  );

  return {
    renamingId,
    renameValue,
    setRenameValue,
    cancelRename: () => setRenamingId(null),
    commitRename,
    handle,
    dialog,
  };
}

export type RunActions = ReturnType<typeof useRunActions>;
