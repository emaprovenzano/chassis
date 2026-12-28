import "./EditorPicker.scss";
import { useCallback, useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { CaretDown, Code } from "@phosphor-icons/react";
import type { EditorOption } from "@/globals/ts/types/DataInterfaces";
import EmptyState from "@/components/ui/emptyState/EmptyState";
import ListRow from "@/components/ui/listRow/ListRow";
import Modal from "@/components/ui/modal/Modal";
import ModalHeader from "@/components/ui/modalHeader/ModalHeader";
import Spinner from "@/components/ui/spinner/Spinner";
import { getEditors } from "@/services/SettingsService";

/** What the last detection answered: the editors, or that reading them failed. */
interface Detection {
  editors: EditorOption[];
  failed: boolean;
}

interface EditorPickerProps {
  /** Accessible name of the choice ("Editor predefinito", "Editor per shop/src"). */
  label: string;
  /** The command stored: one of the detected editors, or one this machine does not have. */
  value: string;
  onChange: (command: string) => void;
}

/** The icon of an editor from its .desktop file, else the generic one (no bundled logos). */
export function EditorIcon({ editor }: { editor?: EditorOption | null }) {
  if (editor?.icon) {
    return (
      <img
        className="edpick__icon"
        src={editor.icon}
        alt=""
        aria-hidden="true"
      />
    );
  }
  return <Code className="edpick__icon ic" aria-hidden="true" />;
}

/**
 * One editor choice for everywhere an editor is chosen: a trigger with the
 * look of the form's dropdown (the chosen editor, or "Scegli editor"), and a popup of the editors
 * installed on this machine, detected at every open. The command alone is never typed: no
 * "Altro…" and no free field.
 */
export default function EditorPicker({
  label,
  value,
  onChange,
}: EditorPickerProps) {
  const { t } = useTranslation("common");
  const [open, setOpen] = useState(false);
  const [searching, setSearching] = useState(false);
  const [detection, setDetection] = useState<Detection | null>(null);
  // The last answer wins: a detection of the mount must not replace a newer one of the popup.
  const request = useRef(0);

  const settle = useCallback((id: number, answer: Detection) => {
    if (id === request.current) {
      setDetection(answer);
      setSearching(false);
    }
  }, []);

  function ask(id: number) {
    getEditors().then(
      (editors) => settle(id, { editors, failed: false }),
      () => settle(id, { editors: [], failed: true })
    );
  }

  // The badge shows the name without opening the popup; the popup asks again every time.
  useEffect(() => {
    const id = ++request.current;
    ask(id);
    return () => {
      request.current += 1;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps -- one read at mount, then the popup's own
  }, [settle]);

  const chosen = detection?.editors.find((item) => item.command === value);
  const name = chosen?.label ?? value;

  function openPicker() {
    const id = ++request.current;
    setOpen(true);
    setSearching(true);
    setDetection(null);
    ask(id);
  }

  function close() {
    setOpen(false);
  }

  return (
    <div className="edpick" role="group" aria-label={label}>
      <button
        type="button"
        className="dd select"
        aria-haspopup="dialog"
        aria-label={label}
        title={value || undefined}
        onClick={openPicker}
      >
        {value && <EditorIcon editor={chosen} />}
        <span
          className={`select__label${value ? "" : " select__label--placeholder"}`}
        >
          {value ? name : t("editorPicker.choose")}
        </span>
        <CaretDown className="ic select__caret" aria-hidden="true" />
      </button>
      {open && (
        <Modal
          variant="dialog"
          onClose={close}
          aria-label={t("editorPicker.title")}
        >
          <ModalHeader title={t("editorPicker.title")} onClose={close} />
          <div className="edpick__body">
            {searching && (
              <EmptyState
                tone="loading"
                icon={<Spinner label={t("editorPicker.searching")} />}
              >
                {t("editorPicker.searching")}
              </EmptyState>
            )}
            {!searching && detection?.failed && (
              <EmptyState tone="error">
                {t("editorPicker.couldNotDetect")}
              </EmptyState>
            )}
            {!searching && detection && !detection.failed && (
              <>
                {detection.editors.length === 0 ? (
                  <EmptyState tone="empty">
                    {t("editorPicker.noneFound")}
                  </EmptyState>
                ) : (
                  <div className="edpick__list">
                    {detection.editors.map((editor) => (
                      <ListRow
                        as="button"
                        key={editor.command}
                        className="edpick__row"
                        selected={editor.command === value}
                        title={editor.command}
                        onClick={() => {
                          onChange(editor.command);
                          close();
                        }}
                      >
                        <span className="l1">
                          <EditorIcon editor={editor} />
                          <span className="t">{editor.label}</span>
                        </span>
                      </ListRow>
                    ))}
                  </div>
                )}
              </>
            )}
          </div>
        </Modal>
      )}
    </div>
  );
}
