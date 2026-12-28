import { useTranslation } from "react-i18next";
import type { RestoreResult } from "@/globals/ts/types/ResInterfaces";
import Modal from "@/components/ui/modal/Modal";
import ModalHeader from "@/components/ui/modalHeader/ModalHeader";
import RestoreMemory from "./RestoreMemory";

interface Props {
  initialSource?: string;
  onRestored: (result: RestoreResult) => void;
  onClose: () => void;
}

/** Settings › Memory › Restore…: the restore form in a modal. */
export default function RestoreMemoryDialog({
  initialSource,
  onRestored,
  onClose,
}: Props) {
  const { t } = useTranslation("memory");
  return (
    <Modal
      variant="action"
      onClose={onClose}
      aria-label={t("backup.restoreDialog.title")}
    >
      <ModalHeader title={t("backup.restoreDialog.title")} onClose={onClose} />
      <RestoreMemory
        initialSource={initialSource}
        onRestored={onRestored}
        onCancel={onClose}
      />
    </Modal>
  );
}
