import "./ModalHeader.scss";
import type { ReactNode } from "react";
import { ArrowLeft, X } from "@phosphor-icons/react";
import { useTranslation } from "react-i18next";
import IconButton from "@/components/ui/iconButton/IconButton";

interface ModalHeaderProps {
  title: ReactNode;
  /** Optional smaller text after the title, e.g. "Step 2 of 5". */
  note?: ReactNode;
  /** Leave out for a dialog that closes through its own buttons (a confirm): no close button. */
  onClose?: () => void;
  /** Shown as a back arrow on the left when given (a detail screen). */
  onBack?: () => void;
  closeLabel?: string;
  closeTitle?: string;
  /** The id of the title, for the dialog's `aria-labelledby`. */
  titleId?: string;
  /** One line under the title saying what the screen is (Settings sections). */
  subtitle?: ReactNode;
  /** No rule under it and more room: the header of a screen that has its own blocks below. */
  bare?: boolean;
}

/**
 * The header of every modal and sheet: a title, an optional back arrow and one close button, all
 * in one row, vertically centred at every size (item 7). One component, one rule
 * in the stylesheet: no modal styles its own header.
 */
export default function ModalHeader({
  title,
  note,
  onClose,
  onBack,
  closeLabel,
  closeTitle,
  titleId,
  subtitle,
  bare = false,
}: ModalHeaderProps) {
  const { t } = useTranslation("common");
  return (
    <header className={`modal-header${bare ? " modal-header--bare" : ""}`}>
      {onBack && (
        <IconButton
          className="modal-header__back"
          onClick={onBack}
          aria-label={t("general.back")}
          title={t("general.back")}
        >
          <ArrowLeft className="ic" aria-hidden="true" />
        </IconButton>
      )}
      {subtitle ? (
        <div className="modal-header__stack">
          <h1 className="modal-header__title" id={titleId}>
            {title}
            {note && <span className="modal-header__note">{note}</span>}
          </h1>
          <p className="modal-header__subtitle">{subtitle}</p>
        </div>
      ) : (
        <h1 className="modal-header__title" id={titleId}>
          {title}
          {note && <span className="modal-header__note">{note}</span>}
        </h1>
      )}
      {onClose && (
        <IconButton
          className="modal-header__close"
          onClick={onClose}
          aria-label={closeLabel ?? t("general.close")}
          title={closeTitle ?? t("modalHeader.closeEsc")}
        >
          <X className="ic" aria-hidden="true" />
        </IconButton>
      )}
    </header>
  );
}
