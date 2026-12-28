import "./StopChassis.scss";
import { Check, Circle } from "@phosphor-icons/react";
import { useTranslation } from "react-i18next";
import ConfirmDialog from "@/components/ui/confirmDialog/ConfirmDialog";
import Modal from "@/components/ui/modal/Modal";
import Spinner from "@/components/ui/spinner/Spinner";
import type { StopState } from "@/services/LiveFeedService";
import type { WorkingSession } from "@/services/ServerService";

/** "Spegni chassis": what is saved, or which working sessions are closed forcibly. */
export function StopChassisDialog({
  sessions,
  onConfirm,
  onCancel,
}: {
  sessions: WorkingSession[];
  onConfirm: () => void;
  onCancel: () => void;
}) {
  const { t } = useTranslation("project");
  const body =
    sessions.length === 0 ? (
      t("stopChassis.saved")
    ) : (
      <>
        <ul className="modal-body__list">
          {sessions.map((s) => (
            <li key={s.id}>{s.title || s.id}</li>
          ))}
        </ul>
        <p>{t("stopChassis.forced")}</p>
      </>
    );
  return (
    <ConfirmDialog
      title={t("stopChassis.title")}
      body={body}
      confirmLabel={t("stopChassis.confirm")}
      danger
      onConfirm={onConfirm}
      onCancel={onCancel}
    />
  );
}

type StepKey = "cancelling" | "extracting" | "closing" | "off";
const STEPS: StepKey[] = ["cancelling", "extracting", "closing", "off"];

/** Over everything while the server stops: every step as a row, in order; then "chassis is off". */
export function StopOverlay({
  state,
  gone,
}: {
  state: StopState;
  gone: boolean;
}) {
  const { t } = useTranslation("project");
  const current = gone ? STEPS.length : STEPS.indexOf(state.phase);
  const extractingIndex = STEPS.indexOf("extracting");
  const label = (key: StepKey) => {
    if (key !== "extracting") {
      return t(`stopChassis.${key}`);
    }
    if (state.phase === "extracting" && !gone && state.total > 0) {
      return t("stopChassis.extractingCount", {
        done: state.done,
        total: state.total,
      });
    }
    if (current > extractingIndex && state.total === 0) {
      return t("stopChassis.nothingToExtract");
    }
    return t("stopChassis.extracting");
  };
  const stateOf = (
    index: number,
    key: StepKey
  ): "done" | "running" | "waiting" => {
    if (gone || index < current) {
      return "done";
    }
    if (index === current && key !== "off") {
      return "running";
    }
    return "waiting";
  };
  return (
    <Modal
      className="stop-steps-modal"
      role="alertdialog"
      aria-live="polite"
      aria-label={t("stopChassis.inProgress")}
    >
      <header className="modal-header">
        <h1 className="modal-header__title">{t("stopChassis.inProgress")}</h1>
      </header>
      <ul className="stop-steps">
        {STEPS.map((key) => {
          const index = STEPS.indexOf(key);
          const status = stateOf(index, key);
          return (
            <li key={key} className="stop-steps__row">
              <span className="stop-steps__label">{label(key)}</span>
              <span className="stop-steps__state">
                {status === "done" ? (
                  <Check
                    className="ic stop-steps__done"
                    aria-label={t("stopChassis.done")}
                  />
                ) : status === "running" ? (
                  <Spinner label={label(key)} />
                ) : (
                  <Circle
                    className="ic stop-steps__waiting"
                    aria-label={t("stopChassis.waiting")}
                  />
                )}
              </span>
            </li>
          );
        })}
      </ul>
      <p
        className="modal-body stop-steps__off-body"
        style={{ visibility: gone ? "visible" : "hidden" }}
      >
        {t("stopChassis.offBody")}
      </p>
    </Modal>
  );
}
