import {
  useEffect,
  useId,
  useRef,
  type KeyboardEvent,
  type ReactNode,
} from "react";
import { useTranslation } from "react-i18next";
import ModalHeader from "@/components/ui/modalHeader/ModalHeader";
import Button from "@/components/ui/button/Button";
import Modal from "@/components/ui/modal/Modal";

interface ConfirmDialogProps {
  title: string;
  body?: ReactNode;
  confirmLabel?: string;
  cancelLabel?: string;
  /** Style the primary action as destructive. */
  danger?: boolean;
  onConfirm: () => void;
  onCancel: () => void;
  /** Focus target when the opener unmounted before the dialog closed. */
  returnFocus?: () => HTMLElement | null;
}

/**
 * Modal confirmation rendered in a body portal. Focus starts on the primary
 * action and is trapped; Enter confirms, Esc cancels, closing returns focus to
 * the element that had it when the dialog opened.
 */
export default function ConfirmDialog({
  title,
  body,
  confirmLabel,
  cancelLabel,
  danger = false,
  onConfirm,
  onCancel,
  returnFocus,
}: ConfirmDialogProps) {
  const { t } = useTranslation("common");
  const dialogRef = useRef<HTMLDivElement>(null);
  const confirmRef = useRef<HTMLButtonElement>(null);
  const cancelRef = useRef<HTMLButtonElement>(null);
  const openerRef = useRef<Element | null>(document.activeElement);
  const returnFocusRef = useRef(returnFocus);
  const titleId = useId();
  const bodyId = useId();

  useEffect(() => {
    returnFocusRef.current = returnFocus;
  }, [returnFocus]);

  useEffect(() => {
    const opener = openerRef.current;
    confirmRef.current?.focus();
    return () => {
      const target =
        opener instanceof HTMLElement &&
        opener.isConnected &&
        opener !== document.body
          ? opener
          : returnFocusRef.current?.();
      target?.focus();
    };
  }, []);

  function handleKeyDown(event: KeyboardEvent<HTMLDivElement>) {
    // The focus ring shows from the first key on, not for the focus the dialog sets itself.
    dialogRef.current?.setAttribute("data-keyboard", "");
    if (event.key === "Escape") {
      event.preventDefault();
      event.stopPropagation();
      onCancel();
      return;
    }
    if (event.key === "Enter") {
      if (document.activeElement === cancelRef.current) {
        return;
      }
      event.preventDefault();
      onConfirm();
      return;
    }
    if (event.key === "Tab") {
      const buttons = [cancelRef.current, confirmRef.current].filter(
        (node): node is HTMLButtonElement => node !== null
      );
      const first = buttons[0];
      const last = buttons[buttons.length - 1];
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault();
        first.focus();
      } else if (!dialogRef.current?.contains(document.activeElement)) {
        event.preventDefault();
        first.focus();
      }
    }
  }

  return (
    <Modal
      ref={dialogRef}
      onClose={onCancel}
      className="modal--confirm"
      role="alertdialog"
      aria-labelledby={titleId}
      aria-describedby={body ? bodyId : undefined}
      onKeyDown={handleKeyDown}
    >
      <ModalHeader title={title} titleId={titleId} />
      {body && (
        <div id={bodyId} className="modal-body">
          {body}
        </div>
      )}
      <div className="modal-acts">
        <Button ref={cancelRef} onClick={onCancel}>
          {cancelLabel ?? t("general.cancel")}
        </Button>
        <Button
          ref={confirmRef}
          variant={danger ? "danger" : "primary"}
          onClick={onConfirm}
        >
          {confirmLabel ?? t("general.confirm")}
        </Button>
      </div>
    </Modal>
  );
}
