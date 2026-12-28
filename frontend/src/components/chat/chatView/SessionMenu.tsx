import { useState, type RefObject } from "react";
import { DotsThree } from "@phosphor-icons/react";
import { closeSession } from "@/services/SessionsService";
import { copyToClipboard } from "@/services/ExportMarkdownService";
import { OpRes } from "@/utils/enums/ActionOps";
import { useTranslation } from "react-i18next";
import ContextMenu from "@/components/sessions/contextMenu/ContextMenu";
import ConfirmDialog from "@/components/ui/confirmDialog/ConfirmDialog";
import IconButton from "@/components/ui/iconButton/IconButton";
import type {
  ConnectionInfo,
  RunSummary,
} from "@/globals/ts/types/ResInterfaces";
import {
  contextMenuItems,
  type ContextMenuItem,
} from "@/services/ContextMenuItemsService";
import { canFork } from "@/services/ConnectionsCapabilitiesService";
import { isTurnUnread } from "@/services/RunsTurnReadService";
import { useTurnRead } from "@/hooks/useTurnRead";
import type { RunActions } from "@/hooks/useRunActions";

interface SessionMenuProps {
  run: RunSummary;
  connections: ConnectionInfo[];
  /** The sidebar's actions (rename, pin, fork...), shared with it. */
  actions: RunActions;
  /** The menu button: the header keeps the ref to return focus to it. */
  buttonRef: RefObject<HTMLButtonElement | null>;
  onExport: () => void;
  onClosed: () => void;
}

/**
 * The "Session actions" button in the header and its menu: the entries of the sidebar menu (without
 * "open", the session is open) plus export, copy of the engine's session id and the terminal command.
 */
export default function SessionMenu({
  run,
  connections,
  actions,
  buttonRef: menuButtonRef,
  onExport,
  onClosed,
}: SessionMenuProps) {
  const { t } = useTranslation("chat");
  const read = useTurnRead();
  const [menuOpen, setMenuOpen] = useState(false);
  const [confirmClose, setConfirmClose] = useState(false);
  const [menuPos, setMenuPos] = useState({ x: 0, y: 0 });
  /** The same button in state: the menu asks for it while rendering. */
  const [menuTrigger, setMenuTrigger] = useState<HTMLButtonElement | null>(
    null
  );

  const runId = run.run_id;
  const resume = run.resume_command ?? null;

  const own: ContextMenuItem[] = [
    { action: "export-all", label: t("sessionMenu.exportConversationMd") },
    ...(run.engine_session_id
      ? [
          {
            action: "copy-session-id" as const,
            label: t("common:general.copySessionId"),
          },
        ]
      : []),
    ...(resume
      ? [
          {
            action: "copy-resume" as const,
            label: t("sessionMenu.continueInATerminal"),
          },
        ]
      : []),
  ];
  // "copy-id" (the run id) is left out: "copy-session-id" is the id people mean here.
  const shared = contextMenuItems(run, isTurnUnread(run, read), {
    fork: canFork(connections.find((item) => item.id === run.connection)),
  }).filter((item) => item.action !== "open" && item.action !== "copy-id");
  const closeAt = shared.findIndex((item) => item.action === "close");
  const at = closeAt >= 0 ? closeAt : shared.length;
  const items = [...shared.slice(0, at), ...own, ...shared.slice(at)];

  async function closeThisSession() {
    setConfirmClose(false);
    if ((await closeSession(runId)) === OpRes.success) {
      onClosed();
    }
  }

  return (
    <>
      <IconButton
        ref={menuButtonRef}
        aria-haspopup="menu"
        aria-expanded={menuOpen}
        aria-label={t("sessionMenu.sessionActions")}
        title={t("sessionMenu.sessionActions")}
        onClick={() => {
          const rect = menuButtonRef.current?.getBoundingClientRect();
          setMenuTrigger(menuButtonRef.current);
          setMenuPos({ x: rect?.right ?? 0, y: (rect?.bottom ?? 0) + 4 });
          setMenuOpen((open) => !open);
        }}
      >
        <DotsThree className="ic" weight="bold" aria-hidden="true" />
      </IconButton>
      {menuOpen && (
        <ContextMenu
          items={items}
          x={menuPos.x}
          y={menuPos.y}
          label={t("sessionMenu.sessionActions")}
          trigger={menuTrigger}
          onAction={(action) => {
            setMenuOpen(false);
            if (action === "export-all") {
              onExport();
            } else if (action === "copy-session-id") {
              void copyToClipboard(run.engine_session_id ?? "");
            } else if (action === "copy-resume") {
              void copyToClipboard(resume ?? "");
            } else if (action === "close") {
              setConfirmClose(true);
            } else {
              void actions.handle(run, action);
            }
          }}
          onClose={() => setMenuOpen(false)}
        />
      )}
      {actions.dialog}
      {confirmClose && (
        <ConfirmDialog
          title={t("sessionMenu.closeThisSession")}
          body={t("sessionMenu.aRunningTurnWill")}
          confirmLabel={t("sessionMenu.closeSession")}
          danger
          returnFocus={() => menuButtonRef.current}
          onCancel={() => setConfirmClose(false)}
          onConfirm={() => void closeThisSession()}
        />
      )}
    </>
  );
}
