import type { FileContent } from "@/globals/ts/types/ResInterfaces";
import { saveFileContent as saveRequest } from "@/api/FilesApi";
import i18n from "@/libs/lang/i18n";
import { failWithToast, statusOf } from "@/services/ApiErrorService";
import type { OpFail } from "@/utils/enums/ActionOps";
export {
  fetchBranches,
  fetchDiff,
  fetchFileContent,
  fetchFilePaths,
  fetchRepos,
  fetchTree,
} from "@/api/FilesApi";

/** The file changed on disk since it was read: the viewer offers a reload. */
export const FILE_CONFLICT = "conflict";

/** Save a file: the stored content, `FILE_CONFLICT` when it changed on disk, or `OpRes.fail` after the toast. */
export async function saveFileContent(
  path: string,
  text: string,
  baseSha256: string
): Promise<FileContent | typeof FILE_CONFLICT | OpFail> {
  try {
    return await saveRequest(path, text, baseSha256);
  } catch (cause) {
    const failed = failWithToast(
      cause,
      i18n.t("files:fileViewer.couldNotSaveThe")
    );
    return statusOf(cause) === 409 ? FILE_CONFLICT : failed;
  }
}
