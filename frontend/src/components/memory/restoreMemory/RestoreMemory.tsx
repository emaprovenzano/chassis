import "./RestoreMemory.scss";
import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { listBackup, restoreBackup } from "@/services/MemoryService";
import {
  chooseFolder,
  folderDialogAvailable,
} from "@/services/ProjectsService";
import type {
  BackupRow,
  RestoreResult,
} from "@/globals/ts/types/ResInterfaces";
import type { ProgressResultState } from "@/globals/ts/types/DataInterfaces";
import { relativeTime } from "@/utils/RelativeTimeUtils";
import Spinner from "@/components/ui/spinner/Spinner";
import Button from "@/components/ui/button/Button";
import ProgressResult from "@/components/ui/progressResult/ProgressResult";
import Hint from "@/components/ui/hint/Hint";
import Banner from "@/components/ui/banner/Banner";
import { errorText } from "@/services/ApiErrorService";

interface Props {
  /** The backup repository already set, offered as the address. */
  initialSource?: string;
  /** Called with what came back, after the answer is shown. */
  onRestored: (result: RestoreResult) => void;
  onCancel: () => void;
  cancelLabel?: string;
  restoreLabel?: string;
  /** With it, the main button becomes this action once the restore is done (the onboarding goes on). */
  onContinue?: () => void;
  continueLabel?: string;
  /** In the onboarding's step 1: the restore, from its start to its end, is a progress view
   *  in place of the form and its footer. */
  progressView?: boolean;
  /** The progress view is on (the step hides what it has around the form). */
  onProgress?: (active: boolean) => void;
}

/**
 * Restore the user memory from a backup repository or a `.bundle` file: where from, "Search", the
 * user memory that will come back and a read-only summary of the project memories, then the footer.
 * Project memories are imported from the Project step, never here. The Restore dialog of Settings
 * and the onboarding's memory step both use it as it is.
 */
export default function RestoreMemory({
  initialSource = "",
  onRestored,
  onCancel,
  cancelLabel,
  restoreLabel,
  onContinue,
  continueLabel,
  progressView = false,
  onProgress,
}: Props) {
  const { t } = useTranslation("memory");
  const { t: common } = useTranslation("common");
  const [kind, setKind] = useState<"repository" | "file">("repository");
  const [repository, setRepository] = useState(initialSource);
  const [file, setFile] = useState("");
  const [rows, setRows] = useState<BackupRow[] | null>(null);
  const [confirm, setConfirm] = useState(false);
  const [busy, setBusy] = useState<"search" | "restore" | null>(null);
  const [error, setError] = useState<string | null>(null);
  // Only the restore's own failure: a search that failed stays in the form, where it can be retried.
  const [restoreError, setRestoreError] = useState<string | null>(null);
  const [done, setDone] = useState<RestoreResult | null>(null);
  // The OS file dialog, when this machine has one: the typed path stays for when it has none.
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

  const source = (kind === "repository" ? repository : file).trim();
  // Done with nothing to go on to (the Settings dialog): "Close" is the one action left.
  const closing = done !== null && !onContinue;
  const user = rows?.find((row) => row.kind === "user") ?? null;
  const projects = rows?.filter((row) => row.kind === "project") ?? [];
  const canRestore = user !== null && (user.has_content !== true || confirm);

  const searchButton = (
    <Button disabled={busy !== null || !source} onClick={() => void search()}>
      {busy === "search" ? (
        <>
          <Spinner label={t("backup.restoreDialog.searching")} />
          {t("backup.restoreDialog.searching")}
        </>
      ) : (
        t("backup.restoreDialog.search")
      )}
    </Button>
  );

  function forget() {
    setRows(null);
    setConfirm(false);
    setError(null);
  }

  async function search(from = source) {
    if (!from) {
      return;
    }
    setBusy("search");
    setError(null);
    try {
      const found = await listBackup(from);
      setRows(found);
      setConfirm(false);
    } catch (cause) {
      setRows(null);
      setError(errorText(cause, t("backup.couldNotLoad")));
    } finally {
      setBusy(null);
    }
  }

  /** "Choose file…": the OS dialog, then the file is searched at once. */
  async function browse() {
    setError(null);
    try {
      const found = await chooseFolder(true);
      if (!found.available) {
        setDialog(false);
        return;
      }
      if (found.path) {
        setFile(found.path);
        forget();
        await search(found.path.trim());
      }
    } catch (cause) {
      setError(errorText(cause, t("backup.restoreDialog.couldNotChoose")));
    }
  }

  async function restore() {
    if (!user) {
      setError(t("backup.restoreDialog.noUserMemory"));
      return;
    }
    setBusy("restore");
    setError(null);
    setRestoreError(null);
    if (progressView) {
      onProgress?.(true);
    }
    try {
      const result = await restoreBackup(source, [user.branch], confirm);
      setDone(result);
      onRestored(result);
    } catch (cause) {
      const text = errorText(cause, t("backup.restoreDialog.restore"));
      if (progressView) {
        setRestoreError(text);
      } else {
        setError(text);
      }
    } finally {
      setBusy(null);
    }
  }

  const progress: ProgressResultState | null = !progressView
    ? null
    : busy === "restore"
      ? "running"
      : restoreError
        ? "error"
        : done
          ? "ok"
          : null;

  function retry() {
    setRestoreError(null);
    setError(null);
    onProgress?.(false);
  }

  if (progress) {
    return (
      <div className="modal__body restore">
        <ProgressResult
          state={progress}
          message={
            progress === "running"
              ? t("backup.restoreDialog.restoring")
              : progress === "ok"
                ? t("backup.restoreDialog.userRestored")
                : common("general.somethingWentWrong")
          }
          detail={progress === "error" ? restoreError : null}
          action={
            progress === "ok"
              ? onContinue
                ? {
                    label: continueLabel ?? t("backup.restoreDialog.restore"),
                    onClick: onContinue,
                  }
                : undefined
              : progress === "error"
                ? { label: common("general.retry"), onClick: retry }
                : undefined
          }
        />
      </div>
    );
  }

  const results = (
    <>
      {rows !== null && rows.length === 0 && (
        <Hint>{t("backup.restoreDialog.nothingFound")}</Hint>
      )}
      {rows !== null && rows.length > 0 && (
        <div className="restore__found">
          {user ? (
            <div className="restore__user">
              <span className="restore__name">
                {t("backup.restoreDialog.userMemory")}
              </span>
              <span className="restore__when">
                {t("backup.restoreDialog.updatedAgo", {
                  when: relativeTime(user.updated),
                })}
              </span>
            </div>
          ) : (
            <Hint>{t("backup.restoreDialog.noUserMemory")}</Hint>
          )}
          {user?.has_content === true && (
            <>
              <Banner variant="warn">
                {t("backup.restoreDialog.userHasContent")}
              </Banner>
              <label className="restore__choice">
                <input
                  type="checkbox"
                  checked={confirm}
                  disabled={done !== null}
                  onChange={(event) => setConfirm(event.target.checked)}
                />
                {t("backup.restoreDialog.confirmUser")}
              </label>
            </>
          )}
          {projects.length > 0 && (
            <div className="restore__summary">
              <span className="restore__legend">
                {t("backup.restoreDialog.projectsInBackup")}
              </span>
              <ul className="restore__list restore__list--summary">
                {projects.map((row) => (
                  <li key={row.branch}>
                    <div className="restore__item">
                      <span className="restore__name">{row.name}</span>
                      <span className="mono restore__branch">{row.branch}</span>
                      <span className="restore__when">
                        {t("backup.restoreDialog.projectAgo", {
                          when: relativeTime(row.updated),
                        })}
                      </span>
                    </div>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>
      )}
    </>
  );

  return (
    <>
      <div className="modal__body restore">
        <fieldset className="restore__from">
          <legend className="restore__legend">
            {t("backup.restoreDialog.from")}
          </legend>
          <label className="restore__choice">
            <input
              type="radio"
              name="restore-source"
              checked={kind === "repository"}
              onChange={() => {
                setKind("repository");
                forget();
              }}
            />
            {t("backup.restoreDialog.fromRepository")}
          </label>
          {kind === "repository" && (
            <div className="restore__row">
              <input
                className="padd__input mono"
                aria-label={t("backup.restoreDialog.repositoryLabel")}
                autoComplete="off"
                data-bwignore
                placeholder="https://github.com/you/chassis-memory.git"
                value={repository}
                onChange={(event) => {
                  setRepository(event.target.value);
                  forget();
                }}
                onKeyDown={(event) => event.key === "Enter" && void search()}
              />
              {searchButton}
            </div>
          )}
          {kind === "repository" && results}
          <label className="restore__choice">
            <input
              type="radio"
              name="restore-source"
              checked={kind === "file"}
              onChange={() => {
                setKind("file");
                forget();
              }}
            />
            <span>
              {t("backup.restoreDialog.fromFile")}{" "}
              <span className="restore__hint">
                {t("backup.restoreDialog.fileHint")}
              </span>
            </span>
          </label>
          {kind === "file" && (
            <div className="restore__row">
              {dialog && (
                <Button disabled={busy !== null} onClick={() => void browse()}>
                  {t("backup.restoreDialog.chooseFile")}
                </Button>
              )}
              <input
                className="padd__input mono"
                aria-label={t("backup.restoreDialog.fileLabel")}
                autoComplete="off"
                data-bwignore
                placeholder="/path/to/chassis-memory.bundle"
                value={file}
                onChange={(event) => {
                  setFile(event.target.value);
                  forget();
                }}
                onKeyDown={(event) => event.key === "Enter" && void search()}
              />
              {searchButton}
            </div>
          )}
          {kind === "file" && results}
        </fieldset>
        <Hint>{t("backup.restoreDialog.note")}</Hint>
        {done && (
          <Banner
            variant="success"
            title={t("backup.restoreDialog.doneTitle")}
            className="restore__result"
            role="status"
          >
            {done.user ? t("backup.restoreDialog.userRestored") : null}
          </Banner>
        )}
        {error && (
          <Banner variant="danger" className="restore__result" role="alert">
            {error}
          </Banner>
        )}
      </div>
      <footer className="modal-acts">
        {closing ? (
          <span />
        ) : (
          <Button onClick={onCancel}>
            {cancelLabel ??
              (done ? common("general.close") : common("general.cancel"))}
          </Button>
        )}
        <Button
          variant="primary"
          disabled={busy !== null || (!closing && done === null && !canRestore)}
          onClick={() =>
            closing
              ? onCancel()
              : done !== null
                ? onContinue?.()
                : void restore()
          }
        >
          {closing ? (
            common("general.close")
          ) : done !== null && onContinue ? (
            (continueLabel ?? restoreLabel ?? t("backup.restoreDialog.restore"))
          ) : busy === "restore" ? (
            <>
              <Spinner label={t("backup.restoreDialog.restoring")} />
              {t("backup.restoreDialog.restoring")}
            </>
          ) : (
            (restoreLabel ?? t("backup.restoreDialog.restore"))
          )}
        </Button>
      </footer>
    </>
  );
}
