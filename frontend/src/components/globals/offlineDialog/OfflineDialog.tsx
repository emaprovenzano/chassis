import "./OfflineDialog.scss";
import Modal from "@/components/ui/modal/Modal";
import { useTranslation } from "react-i18next";

/** Shown over the workbench while the server is unreachable or this browser is not logged in. */
export default function OfflineDialog({ offline }: { offline: boolean }) {
  const { t } = useTranslation("globals");
  return (
    <Modal
      role="alertdialog"
      overlayClassName="offline-overlay"
      aria-labelledby="offline-title"
    >
      <div className="modal-title" id="offline-title">
        {offline
          ? t("offlineDialog.connectionLost")
          : t("offlineDialog.notLoggedIn")}
      </div>
      <div className="modal-body">
        {offline
          ? t("offlineDialog.theServerIsNot")
          : t("offlineDialog.notLoggedInBody")}
      </div>
    </Modal>
  );
}
