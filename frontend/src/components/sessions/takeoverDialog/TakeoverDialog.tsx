import ConfirmDialog from "@/components/ui/confirmDialog/ConfirmDialog";
import { useTranslation } from "react-i18next";

interface TakeoverDialogProps {
  /** Pid of the process holding the session, when the backend reported it. */
  pid: number | null;
  onConfirm: () => void;
  onCancel: () => void;
  returnFocus?: () => HTMLElement | null;
}

/**
 * The take-over confirmation, shared by "Continue in chassis" on an
 * external run and by reopening a closed session held by a live terminal.
 */
export default function TakeoverDialog({
  pid,
  onConfirm,
  onCancel,
  returnFocus,
}: TakeoverDialogProps) {
  const { t } = useTranslation("sessions");
  return (
    <ConfirmDialog
      title={t("takeoverDialog.sessionOpenInAnother")}
      body={
        pid
          ? t("takeoverDialog.openInTerminalPid", { pid })
          : t("takeoverDialog.openInTerminal")
      }
      confirmLabel={t("takeoverDialog.closeAndContinue")}
      returnFocus={returnFocus}
      onCancel={onCancel}
      onConfirm={onConfirm}
    />
  );
}
