import type { ReactNode } from "react";
import { useTranslation } from "react-i18next";
import StepProgress from "@/components/ui/stepProgress/StepProgress";
import Modal from "@/components/ui/modal/Modal";
import ModalHeader from "@/components/ui/modalHeader/ModalHeader";

interface ProviderModalFrameProps {
  title: string;
  note?: string;
  titleId?: string;
  onClose: () => void;
  onBack?: () => void;
  /** The buttons of the footer, right-aligned, primary last. */
  footer: ReactNode;
  /** A narrow modal that is only as tall as its content: the first step, a short list of cards. */
  compact?: boolean;
  /** Where the person is in the connection steps; shown as the counter and the progress bar. */
  step?: { n: number; total: number };
  children: ReactNode;
}

/**
 * The shell every connection modal uses: one action-modal size, the header and the
 * footer stay, only the body scrolls. One place, so the three paths and the edit modal agree.
 */
export default function ProviderModalFrame({
  title,
  note,
  titleId,
  onClose,
  onBack,
  footer,
  compact = false,
  step,
  children,
}: ProviderModalFrameProps) {
  const { t } = useTranslation();
  return (
    <Modal
      variant="action"
      className={`modal--wizard${compact ? " modal--compact" : ""}`}
      onClose={onClose}
      aria-labelledby={titleId}
    >
      <ModalHeader
        title={title}
        note={step ? t("settings:addProviderModal.stepOf", step) : note}
        titleId={titleId}
        onClose={onClose}
        onBack={onBack}
      />
      {step && (
        <StepProgress
          current={step.n}
          total={step.total}
          label={t("settings:addProviderModal.stepOf", step)}
        />
      )}
      <div className="modal__body form-rows">{children}</div>
      <footer className="modal-acts">{footer}</footer>
    </Modal>
  );
}
