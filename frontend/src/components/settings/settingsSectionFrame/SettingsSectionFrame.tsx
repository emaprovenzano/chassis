import "./SettingsSectionFrame.scss";
import type { ReactNode } from "react";
import { useTranslation } from "react-i18next";
import type { SectionStatus } from "@/hooks/useSectionStatus";
import Button from "@/components/ui/button/Button";
import Spinner from "@/components/ui/spinner/Spinner";
import StatusText from "@/components/ui/statusText/StatusText";

interface SaveBar {
  onSave: () => void;
  /** Drops the drafts: the section shows what is saved again. */
  onCancel: () => void;
  /** Nothing changed (or the draft is not valid): Save stays off. */
  disabled?: boolean;
  /** The Save label when it is not the plain "Save" (Memory: "Save and back up"). */
  label?: string;
  /** What the busy Save button says while it works (default "Saving…"). */
  busyLabel?: string;
}

interface SettingsSectionFrameProps {
  status?: Pick<SectionStatus, "note" | "noteError" | "saved" | "saving">;
  /** Cancel and Save under the blocks. A section with nothing to save passes none: no footer. */
  save?: SaveBar;
  children: ReactNode;
}

/** The scrolling body of a Settings section and, when it saves, the one footer under it. */
export default function SettingsSectionFrame({
  status,
  save,
  children,
}: SettingsSectionFrameProps) {
  const { t } = useTranslation("common");
  return (
    <>
      <div className="modal__body settings-body">{children}</div>
      {save && (
        <footer className="modal-acts">
          {status?.saved && !status.note && (
            <StatusText
              variant="form-ok"
              as="span"
              className="modal-acts__note"
            >
              {t("general.saved")}
            </StatusText>
          )}
          {status?.note && (
            <StatusText
              as="span"
              variant={status.noteError ? "form-error" : "form-ok"}
              className="modal-acts__note"
              role={status.noteError ? "alert" : undefined}
            >
              {status.note}
            </StatusText>
          )}
          <Button disabled={status?.saving} onClick={save.onCancel}>
            {t("general.cancel")}
          </Button>
          <Button
            variant="primary"
            disabled={status?.saving || save.disabled}
            onClick={save.onSave}
          >
            {status?.saving ? (
              <>
                <Spinner
                  label={save.busyLabel ?? t("settings:shared.saving")}
                />
                {save.busyLabel ?? t("settings:shared.saving")}
              </>
            ) : (
              (save.label ?? t("general.save"))
            )}
          </Button>
        </footer>
      )}
    </>
  );
}
