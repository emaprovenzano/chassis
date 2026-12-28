import { useEffect, useId, useMemo, useState, type KeyboardEvent } from "react";
import type { ConnectionInfo } from "@/globals/ts/types/ResInterfaces";
import type { SessionKind, TodoItem } from "@/globals/ts/types/DataInterfaces";
import {
  buildModelOptions,
  firstChoice,
  pickModel,
  splitModel,
} from "@/services/ConnectionsModelOptionsService";
import {
  KIND_HINTS,
  KIND_LABELS,
  MODEL_KINDS,
  defaultEffort,
  effortOptions,
  effortLabel,
} from "@/services/SessionsService";
import { useTranslation } from "react-i18next";
import ModalHeader from "@/components/ui/modalHeader/ModalHeader";
import Select from "@/components/ui/select/Select";
import ModelPicker from "@/components/ui/modelPicker/ModelPicker";
import Tabs from "@/components/ui/tabs/Tabs";
import Button from "@/components/ui/button/Button";
import Modal from "@/components/ui/modal/Modal";

export interface TodoStart {
  kind: SessionKind;
  /** ``connection|model`` */
  model: string;
  effort: string;
}

interface StartTodoDialogProps {
  todo: TodoItem;
  connections: ConnectionInfo[];
  onCancel: () => void;
  onConfirm: (start: TodoStart) => void;
}

/** Asks which kind of session to open for a todo, then hands over to the init screen. */
export default function StartTodoDialog({
  todo,
  connections,
  onCancel,
  onConfirm,
}: StartTodoDialogProps) {
  const { t } = useTranslation("common");
  const [kind, setKind] = useState<SessionKind>("reasoning");
  const [override, setOverride] = useState<string | null>(null);
  const [effortOverride, setEffortOverride] = useState<string | null>(null);
  const titleId = useId();
  const options = useMemo(() => buildModelOptions(connections), [connections]);
  const selected = pickModel(options, override, firstChoice(connections));
  const chosen = splitModel(selected);
  const efforts = useMemo(
    () =>
      effortOptions(connections, chosen?.connection ?? "", chosen?.model ?? ""),
    [connections, chosen?.connection, chosen?.model]
  );
  const effort =
    effortOverride && efforts.includes(effortOverride)
      ? effortOverride
      : defaultEffort(
          efforts,
          connections.find((item) => item.id === chosen?.connection)
            ?.default_effort
        );

  useEffect(() => {
    function handleKeyDown(event: globalThis.KeyboardEvent) {
      if (event.key === "Escape") {
        event.stopPropagation();
        onCancel();
      }
    }
    document.addEventListener("keydown", handleKeyDown, true);
    return () => document.removeEventListener("keydown", handleKeyDown, true);
  }, [onCancel]);

  function handleEnter(event: KeyboardEvent<HTMLDivElement>) {
    const target = event.target as HTMLElement;
    if (
      event.key === "Enter" &&
      target.tagName !== "BUTTON" &&
      target.tagName !== "SELECT"
    ) {
      event.preventDefault();
      onConfirm({ kind, model: selected, effort });
    }
  }

  return (
    <Modal
      variant="action"
      className="start-todo"
      onClose={onCancel}
      aria-labelledby={titleId}
      onKeyDown={handleEnter}
    >
      <ModalHeader
        title={t("todo:startTodoDialog.startASession")}
        titleId={titleId}
        onClose={onCancel}
      />
      <div className="modal__body start-todo__body">
        <p className="start-todo__task">
          <span className="mono">{todo.id}</span>
          <span>{todo.title}</span>
        </p>
        <div className="start-todo__field">
          <span className="start-todo__label">{t("general.sessionType")}</span>
          <Tabs
            variant="segmented"
            label={t("general.sessionType")}
            value={kind}
            onChange={(id) => {
              setKind(id);
              setOverride(null);
              setEffortOverride(null);
            }}
            items={MODEL_KINDS.map((id) => ({ id, label: t(KIND_LABELS[id]) }))}
          />
          <span className="start-todo__hint">{t(KIND_HINTS[kind])}</span>
        </div>
        <div className="start-todo__field">
          <span className="start-todo__label">{t("general.model")}</span>
          <ModelPicker
            variant="single"
            label={t("general.model")}
            value={selected}
            disabled={options.length === 0}
            options={
              options.length === 0
                ? [{ value: "", label: t("general.noModelAvailable") }]
                : options.map((option) => ({
                    value: option.value,
                    label: option.label,
                  }))
            }
            onChange={setOverride}
          />
        </div>
        <div className="start-todo__field">
          <span className="start-todo__label">
            {t("general.reasoningEffort")}
          </span>
          <Select
            label={t("general.effort")}
            value={effort}
            options={efforts.map((item) => ({
              value: item,
              label: t("todo:startTodoDialog.effort", {
                level: effortLabel(item),
              }),
            }))}
            onChange={setEffortOverride}
          />
        </div>
      </div>
      <div className="modal-acts">
        <Button onClick={onCancel}>{t("general.cancel")}</Button>
        <Button
          variant="primary"
          autoFocus
          disabled={options.length === 0}
          onClick={() => onConfirm({ kind, model: selected, effort })}
        >
          {t("general.continue")}
        </Button>
      </div>
    </Modal>
  );
}
