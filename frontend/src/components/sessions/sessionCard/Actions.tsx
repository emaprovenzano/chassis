import { FolderOpen } from "@phosphor-icons/react";
import { useTranslation } from "react-i18next";
import { useEditors } from "@/hooks/useEditors";
import { useProjectEditors } from "@/hooks/useProjectEditors";
import {
  openProjectEditor,
  openProjectTarget,
} from "@/services/ProjectService";
import { EditorIcon } from "@/components/editors/editorPicker/EditorPicker";
import Button from "@/components/ui/button/Button";

interface ActionsProps {
  /** The project root: the folder button opens it. */
  projectRoot: string;
  /** What the project is called: every row is written `<name>/<path>`. */
  projectName: string;
}

/**
 * The quick actions: open the folder, and one row per saved editor row. Rows,
 * not buttons: a quiet ghost line each, like the repo rows above them, with a label that truncates
 * instead of running past the card.
 */
export default function Actions({ projectRoot, projectName }: ActionsProps) {
  const { t } = useTranslation("sessions");
  const state = useEditors();
  const rows = useProjectEditors();
  const name = projectName || t("sessionCard.theProject");
  const openFolder = t("sessionCard.actions.openFolder");
  return (
    <div className="session-card__actions">
      <Button
        variant="ghost"
        className="session-card__action"
        title={openFolder}
        disabled={!projectRoot}
        onClick={() => void openProjectTarget("folder")}
      >
        <FolderOpen className="ic" aria-hidden="true" />
        <span className="session-card__action-label">{openFolder}</span>
      </Button>
      {rows.map((row) => {
        const editor = state?.editors.find(
          (item) => item.command === row.editor
        );
        // A row whose editor is not on this machine shows no button.
        if (!editor) {
          return null;
        }
        const path =
          row.path === "."
            ? `${name}/`
            : `${name}/${row.path.replace(/\/+$/, "")}/`;
        const text = t("sessionCard.actions.openIn", {
          path,
          editor: editor.label,
        });
        return (
          <Button
            key={row.path}
            variant="ghost"
            className="session-card__action"
            aria-label={text}
            title={text}
            onClick={() => void openProjectEditor(row.path)}
          >
            <EditorIcon editor={editor} />
            <span className="session-card__action-label">{text}</span>
          </Button>
        );
      })}
    </div>
  );
}
