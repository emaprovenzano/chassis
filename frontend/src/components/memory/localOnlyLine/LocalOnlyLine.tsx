import "./LocalOnlyLine.scss";
import type { SyncOverview } from "@/globals/ts/types/ResInterfaces";
import { storesWithoutRemote } from "@/utils/NoRemoteUtils";
import i18n from "@/libs/lang/i18n";
import { CloudSlash, X } from "@phosphor-icons/react";
import { useTranslation } from "react-i18next";
import IconButton from "@/components/ui/iconButton/IconButton";

/**
 * The muted line "Only on this machine: user and project memory · Add a remote", shared by the
 * bottom of History and the project home. Renders nothing when every store has a remote.
 */
export default function LocalOnlyLine({
  overview,
  projectId,
  onAddRemote,
  onClose,
  hiddenKeys = [],
}: {
  overview: SyncOverview;
  projectId: string | null;
  onAddRemote?: () => void;
  /** Shows a dismiss button; the caller remembers which stores it hid (`hiddenKeys`). */
  onClose?: (keys: string[]) => void;
  hiddenKeys?: string[];
}) {
  const { t } = useTranslation("memory");
  const local = storesWithoutRemote(overview, projectId).filter(
    (store) => !hiddenKeys.includes(store.key)
  );
  if (local.length === 0) return null;
  const names = new Intl.ListFormat(i18n.language, {
    type: "conjunction",
  }).format(local.map((store) => store.label.toLowerCase()));
  return (
    <p className="local-only" role="note">
      <CloudSlash className="ic" aria-hidden="true" />
      <span
        className="local-only__text"
        title={t("historyView.localOnly", { stores: names })}
      >
        {t("historyView.localOnly", { stores: names })}
      </span>
      {onAddRemote && (
        <button type="button" className="mem-link" onClick={onAddRemote}>
          {t("historyView.addRemote")}
        </button>
      )}
      {onClose && (
        <IconButton
          onClick={() => onClose(local.map((store) => store.key))}
          aria-label={t("common:general.dismiss")}
          title={t("common:general.dismiss")}
        >
          <X className="ic" aria-hidden="true" />
        </IconButton>
      )}
    </p>
  );
}
