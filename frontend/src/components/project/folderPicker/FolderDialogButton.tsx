import { FolderOpen } from "@phosphor-icons/react";
import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import {
  chooseFolder,
  folderDialogAvailable,
} from "@/services/ProjectsService";
import Button from "@/components/ui/button/Button";

interface FolderDialogButtonProps {
  /** The folder the person chose: never an empty path. */
  onPick: (folder: string) => void;
  /** The dialog could not open or the picker failed: the caller shows the reason. */
  onError: (cause: unknown) => void;
}

/**
 * "Choose folder…", the OS folder dialog, shown only on a machine that has one. The add-project
 * wizard, the onboarding's project step and the Locate row of a missing project share it.
 */
export default function FolderDialogButton({
  onPick,
  onError,
}: FolderDialogButtonProps) {
  const { t } = useTranslation("project");
  const [dialog, setDialog] = useState(false);

  useEffect(() => {
    let active = true;
    folderDialogAvailable().then(
      (found) => active && setDialog(found.available),
      () => undefined
    );
    return () => {
      active = false;
    };
  }, []);

  if (!dialog) {
    return null;
  }

  async function browse() {
    try {
      const found = await chooseFolder();
      if (!found.available) {
        setDialog(false);
        return;
      }
      if (found.path) {
        onPick(found.path);
      }
    } catch (cause) {
      onError(cause);
    }
  }

  return (
    <Button onClick={() => void browse()}>
      <FolderOpen className="ic" aria-hidden="true" />{" "}
      {t("addProjectModal.chooseFolder")}
    </Button>
  );
}
