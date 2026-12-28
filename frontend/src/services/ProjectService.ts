import i18n from "@/libs/lang/i18n";
import { guardedOp } from "@/services/ApiErrorService";
import type { OpRes } from "@/utils/enums/ActionOps";
import {
  openProjectEditor as openEditorRequest,
  openProjectTarget as openRequest,
} from "@/api/ProjectApi";

export { fetchMe, fetchProject } from "@/api/ProjectApi";

/** The project root in the file manager or in the editor: `OpRes.success`, or a toast. */
export function openProjectTarget(target: "folder" | "editor"): Promise<OpRes> {
  return guardedOp(
    () => openRequest(target),
    i18n.t(
      target === "editor"
        ? "sessions:sessionCard.couldNotOpenEditor"
        : "sessions:sessionCard.couldNotOpenFolder"
    )
  );
}

/** One folder of the project in the editor its row names. */
export function openProjectEditor(path: string): Promise<OpRes> {
  return guardedOp(
    () => openEditorRequest(path),
    i18n.t("sessions:sessionCard.couldNotOpenEditor")
  );
}
