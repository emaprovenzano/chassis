import { effortLabel } from "@/services/SessionsService";
import { useEffect, useState } from "react";
import { fetchAppSettings, putAppSettings } from "@/services/ProjectsService";
import "./MemorySection.scss";
import {
  downloadBackup,
  fetchBackup,
  fetchRemote,
  fetchSync,
  pushBackup,
  pushStore,
} from "@/services/MemoryService";
import type { SyncStatus } from "@/globals/ts/types/DataInterfaces";
import type {
  AppSettingsData,
  BackupStatus,
  ConnectionInfo,
} from "@/globals/ts/types/ResInterfaces";
import { relativeTime } from "@/utils/RelativeTimeUtils";
import { saveBlob } from "@/utils/DownloadUtils";
import { errorText } from "@/services/ApiErrorService";
import RestoreMemoryDialog from "@/components/memory/restoreMemory/RestoreMemoryDialog";
import { cheapestModel, lowestEffort } from "@/utils/ExtractionModelUtils";
import {
  modelPickerOptions,
  offeredModels,
} from "@/services/ConnectionsModelOptionsService";
import { useTranslation } from "react-i18next";
import i18n from "@/libs/lang/i18n";
import Button from "@/components/ui/button/Button";
import StatusText from "@/components/ui/statusText/StatusText";
import Card from "@/components/ui/card/Card";
import Spinner from "@/components/ui/spinner/Spinner";
import { Check, PencilSimple } from "@phosphor-icons/react";
import IconButton from "@/components/ui/iconButton/IconButton";
import BackupRepoField from "@/components/memory/backupRepoField/BackupRepoField";
import { useBackupCheck } from "@/hooks/useBackupCheck";
import Disclosure from "@/components/ui/disclosure/Disclosure";
import Field from "@/components/ui/field/Field";
import Select from "@/components/ui/select/Select";
import ModelPicker from "@/components/ui/modelPicker/ModelPicker";
import Switch from "@/components/ui/switch/Switch";
import SettingsSectionFrame from "@/components/settings/settingsSectionFrame/SettingsSectionFrame";
import { useSectionStatus } from "@/hooks/useSectionStatus";

type FetchState = {
  ok: boolean;
  ahead: number | null;
  behind: number | null;
  error: string | null;
};

/** When a memory repository is pushed: ``[memory] push``. */
type PushMode = "manual" | "on-stop" | "auto";

/** One line under the memory's remote field: what the remote has, or why it cannot be asked. */
function memoryStatusText(state: {
  remote: string;
  checking: boolean;
  fetch: FetchState | null;
  local: number | null;
}): string {
  if (!state.remote) {
    return i18n.t("settings:memorySection.noRemote");
  }
  if (state.checking) {
    return i18n.t("settings:memorySection.checking");
  }
  if (state.fetch && state.fetch.ok) {
    return i18n.t("settings:memorySection.commitsToSendCommits", {
      ahead: state.fetch.ahead ?? 0,
      behind: state.fetch.behind ?? 0,
    });
  }
  if (state.fetch && state.fetch.error) {
    return i18n.t("settings:memorySection.commitsToSend", {
      error: state.fetch.error,
      ahead: state.local ?? 0,
    });
  }
  return i18n.t("settings:memorySection.commitsToSend2", {
    ahead: state.local ?? 0,
  });
}

/** The user memory (shared by every project): its git remote, and what is waiting to be pushed. */
export default function MemorySection({
  connections = [],
}: {
  connections?: ConnectionInfo[];
}) {
  const { t } = useTranslation("settings");
  const status = useSectionStatus();
  const { showNote } = status;
  const [app, setApp] = useState<AppSettingsData | null>(null);
  const [remote, setRemote] = useState<string | null>(null);
  const [push, setPush] = useState<PushMode | null>(null);
  const [extraction, setExtraction] = useState<"on" | "off" | null>(null);
  const [extConnection, setExtConnection] = useState<string | null>(null);
  const [extModel, setExtModel] = useState<string | null>(null);
  const [userSync, setUserSync] = useState<SyncStatus | null>(null);
  const [fetchState, setFetchState] = useState<FetchState | null>(null);
  const [backup, setBackup] = useState<string | null>(null);
  const [backupDir, setBackupDir] = useState<string | null>(null);
  const [backupState, setBackupState] = useState<BackupStatus | null>(null);
  const [backingUp, setBackingUp] = useState(false);
  const [restoring, setRestoring] = useState(false);
  /** The saved address is shown as read-only text until "Change" is pressed. */
  const [changing, setChanging] = useState(false);
  const backupCheck = useBackupCheck();
  /** The last back-up, per memory: true saved, false failed (shown as a check or a red note). */
  const [rowResults, setRowResults] = useState<Record<string, boolean>>({});
  /** The backup file: being built, saved under this name, or refused with this reason. */
  const [exported, setExported] = useState<
    | { state: "busy" }
    | { state: "done"; name: string }
    | { state: "error"; reason: string }
    | null
  >(null);

  async function exportFile() {
    setExported({ state: "busy" });
    try {
      const file = await downloadBackup();
      saveBlob(file.blob, file.name);
      setExported({ state: "done", name: file.name });
    } catch (cause) {
      setExported({
        state: "error",
        reason: errorText(cause, i18n.t("memory:backup.exportFailed")),
      });
    }
  }

  function loadBackup() {
    fetchBackup().then(setBackupState, () =>
      showNote(i18n.t("memory:backup.couldNotLoad"), true)
    );
  }

  useEffect(() => {
    let active = true;
    fetchBackup().then(
      (data) => active && setBackupState(data),
      () => active && showNote(i18n.t("memory:backup.couldNotLoad"), true)
    );
    return () => {
      active = false;
    };
  }, [showNote]);

  useEffect(() => {
    let active = true;
    fetchAppSettings().then(
      (data) => active && setApp(data),
      () =>
        active && showNote(i18n.t("settings:memorySection.couldNotLoad"), true)
    );
    return () => {
      active = false;
    };
  }, [showNote]);

  // The local count first, then the remote. The fetch can take 10 s on the server, so the answer
  // arrives in its own state; until it does the status says "checking…". Opening the section
  // again mounts it again, which is what makes it check again.
  useEffect(() => {
    let active = true;
    fetchSync()
      .then(
        (data) => active && setUserSync(data.user),
        () => undefined
      )
      .finally(() => {
        if (!active) {
          return;
        }
        fetchRemote()
          .then((result) => {
            if (!active) {
              return;
            }
            setFetchState(result);
            if (result.ahead !== null) {
              setUserSync((current) =>
                current ? { ...current, unpushed: result.ahead } : current
              );
            }
          })
          .catch((cause: unknown) => {
            if (active) {
              setFetchState({
                ok: false,
                ahead: null,
                behind: null,
                error:
                  cause instanceof Error
                    ? cause.message
                    : i18n.t("settings:memorySection.couldNotCheck"),
              });
            }
          });
      });
    return () => {
      active = false;
    };
  }, []);

  // The pickers show what the extraction really uses: a saved choice, else the automatic one
  // (resolved by the server). A saved value the catalog no longer has stays listed.
  const resolved = app?.extraction?.resolved ?? null;
  const usable = connections.filter((item) => item.available);
  const connectionValue =
    extConnection ??
    (app?.extraction?.connection || resolved?.connection || "");
  const picked = usable.find((item) => item.id === connectionValue);
  const models = picked ? offeredModels(picked) : [];
  const connectionOptions = [
    ...usable.map((item) => ({ value: item.id, label: item.label })),
    ...(connectionValue && !picked
      ? [{ value: connectionValue, label: connectionValue }]
      : []),
  ];
  const modelValue =
    extModel ??
    (app?.extraction?.model ||
      (resolved?.connection === connectionValue
        ? resolved.model
        : cheapestModel(models)));
  // A saved value the catalog no longer lists stays visible, tagged by the connection when known.
  const modelChoices =
    modelValue && !models.includes(modelValue)
      ? [...models, modelValue]
      : models;
  // The lowest effort the model supports, fixed: shown, never chosen.
  const effort =
    lowestEffort(picked?.efforts?.[modelValue]) ??
    (resolved?.connection === connectionValue && resolved.model === modelValue
      ? resolved.effort
      : null);

  const extractionValue: "on" | "off" =
    extraction ?? (app?.extraction?.enabled === false ? "off" : "on");

  function saveMemory(thenBackUp: boolean) {
    void status.save(async () => {
      // A new address is tried first: the server must be able to reach it with the user's login.
      if (backup !== null && backup.trim() !== savedBackup) {
        if (!(await backupCheck.run(backup)).ok) {
          return false; // the field says why; nothing is saved
        }
      }
      const next = await putAppSettings({
        memory: {
          remote: remote ?? app?.memory?.remote ?? "",
          ...(push !== null && { push }),
          ...(backup !== null && { backup }),
          ...(backupDir !== null && { backup_dir: backupDir }),
          ...(extraction !== null && { extraction }),
          ...(extConnection !== null && {
            extraction_connection: extConnection,
          }),
          ...(extModel !== null && { extraction_model: extModel }),
        },
      });
      setApp(next);
      resetDrafts();
      loadBackup();
      if (thenBackUp) {
        await backUpNow();
        return false; // the back-up's own note stays in the footer
      }
    }, t("shared.couldNotSave"));
  }

  function resetDrafts() {
    setBackup(null);
    setBackupDir(null);
    setRemote(null);
    setPush(null);
    setExtraction(null);
    setExtConnection(null);
    setExtModel(null);
    setChanging(false);
    backupCheck.reset();
  }

  async function pushUser() {
    showNote(null);
    try {
      const result = await pushStore("user");
      showNote(
        result.ok
          ? t("memorySection.pushed")
          : (result.error ?? t("memorySection.pushFailed")),
        !result.ok
      );
      fetchSync().then(
        (data) => setUserSync(data.user),
        () => undefined
      );
    } catch (cause) {
      showNote(
        cause instanceof Error ? cause.message : t("memorySection.pushFailed"),
        true
      );
    }
  }

  async function backUpNow() {
    showNote(null);
    setBackingUp(true);
    setRowResults({});
    try {
      const rows = await pushBackup();
      setRowResults(
        Object.fromEntries(rows.map((row) => [row.branch, row.ok]))
      );
      const failed = rows.filter((row) => !row.ok);
      showNote(
        failed.length === 0
          ? i18n.t("memory:backup.pushedAll")
          : i18n.t("memory:backup.pushedSome", {
              names: failed
                .map((row) =>
                  row.branch === "user"
                    ? i18n.t("memory:backup.userMemory")
                    : row.name
                )
                .join(", "),
            }),
        failed.length > 0
      );
    } catch (cause) {
      showNote(
        cause instanceof Error ? cause.message : t("memorySection.pushFailed"),
        true
      );
    } finally {
      setBackingUp(false);
      loadBackup();
    }
  }

  const savedBackup = backupState?.backup ?? app?.memory?.backup ?? "";
  const backupValue = backup ?? savedBackup;
  const hasBackup = savedBackup !== "";
  const remoteValue = remote ?? userSync?.remote ?? app?.memory?.remote ?? "";
  const checking = fetchState === null;
  const effectiveUnpushed = fetchState?.ok
    ? fetchState.ahead
    : (userSync?.unpushed ?? null);
  const memoryStatus = memoryStatusText({
    remote: remoteValue,
    checking,
    fetch: fetchState,
    local: userSync?.unpushed ?? null,
  });

  const dirty =
    (backup !== null && backup.trim() !== savedBackup) ||
    (backupDir !== null && backupDir !== (backupState?.backup_dir ?? "")) ||
    (remote !== null && remote !== (app?.memory?.remote ?? "")) ||
    push !== null ||
    extraction !== null ||
    extConnection !== null ||
    extModel !== null;
  // A first address saves and backs up in one go: that is what the person came to do.
  const firstBackup = !hasBackup && backupValue.trim() !== "";

  const stores = backupState?.stores ?? [];
  const toSend = stores.reduce((sum, store) => sum + (store.unpushed ?? 0), 0);
  const pushedTimes = stores
    .map((store) => store.last_push)
    .filter((when): when is string => Boolean(when))
    .sort();
  const everyPushed = stores.length > 0 && pushedTimes.length === stores.length;
  const diverged = stores.some((store) => store.diverged);
  const state = diverged
    ? { warn: true, text: i18n.t("memory:backup.divergedSome") }
    : toSend > 0
      ? { warn: true, text: i18n.t("memory:backup.toSend", { count: toSend }) }
      : everyPushed
        ? {
            warn: false,
            text: i18n.t("memory:backup.allSaved", {
              when: relativeTime(pushedTimes[pushedTimes.length - 1]),
            }),
          }
        : { warn: true, text: i18n.t("memory:backup.notYet") };

  const repoInput = (
    <BackupRepoField
      id="memory-backup-repo"
      value={backupValue}
      onChange={setBackup}
      check={backupCheck}
      locked={hasBackup && !changing}
      action={
        hasBackup && !changing ? (
          <IconButton
            aria-label={i18n.t("memory:backup.change")}
            title={i18n.t("memory:backup.change")}
            onClick={() => setChanging(true)}
          >
            <PencilSimple className="ic" aria-hidden="true" />
          </IconButton>
        ) : undefined
      }
    />
  );
  const repoLabel = (
    <label className="memory-backup__label" htmlFor="memory-backup-repo">
      {i18n.t("memory:backup.repository")}
    </label>
  );

  return (
    <SettingsSectionFrame
      status={status}
      save={{
        onSave: () => saveMemory(firstBackup),
        onCancel: resetDrafts,
        disabled: !dirty,
        label: firstBackup ? i18n.t("memory:backup.saveAndBackUp") : undefined,
        busyLabel: backingUp ? i18n.t("memory:backup.pushing") : undefined,
      }}
    >
      {hasBackup ? (
        <Card
          flush
          title={i18n.t("memory:backup.title")}
          hint={
            backupState ? (
              <span
                className={`card__state ${state.warn ? "is-warn" : "is-ok"}`}
              >
                {state.text}
              </span>
            ) : undefined
          }
          action={
            <Button
              variant="primary"
              disabled={backingUp || backup !== null}
              onClick={() => void backUpNow()}
            >
              {backingUp ? (
                <>
                  <Spinner label={i18n.t("memory:backup.pushing")} />
                  {i18n.t("memory:backup.pushing")}
                </>
              ) : (
                i18n.t("memory:backup.pushNow")
              )}
            </Button>
          }
        >
          <div className="memory-backup__repo">
            {repoLabel}
            {repoInput}
            <span className="card__note">{i18n.t("memory:backup.intro")}</span>
          </div>
          {backup === null && (
            <ul className="card-rows memory-backup__stores">
              {stores.map((store) => (
                <li key={store.branch}>
                  <span className="memory-backup__name">
                    {store.branch === "user"
                      ? i18n.t("memory:backup.userMemory")
                      : store.name}
                  </span>
                  <span
                    className={`memory-backup__when${store.diverged || store.unpushed || rowResults[store.branch] === false ? " is-warn" : ""}`}
                  >
                    {backingUp ? (
                      <Spinner label={i18n.t("memory:backup.pushing")} />
                    ) : rowResults[store.branch] ? (
                      <Check
                        className="ic memory-backup__ok"
                        weight="bold"
                        aria-label={i18n.t("memory:backup.pushedAll")}
                      />
                    ) : null}{" "}
                    {store.diverged
                      ? i18n.t("memory:backup.diverged")
                      : store.unpushed
                        ? i18n.t("memory:backup.toSend", {
                            count: store.unpushed,
                          })
                        : store.last_push
                          ? i18n.t("memory:backup.pushedAgo", {
                              when: relativeTime(store.last_push),
                            })
                          : i18n.t("memory:backup.never")}
                  </span>
                </li>
              ))}
            </ul>
          )}
          {backupState && backupState.restorable.length > 0 && (
            <p className="card__note memory-backup__waiting">
              {i18n.t("memory:backup.waiting", {
                count: backupState.restorable.length,
                names: backupState.restorable
                  .map((item) => item.name)
                  .join(", "),
              })}
            </p>
          )}
        </Card>
      ) : (
        <Card
          tone="accent"
          title={i18n.t("memory:backup.title")}
          hint={
            <span className="card__state is-warn">
              {i18n.t("memory:backup.notSet")}
            </span>
          }
        >
          <div className="memory-backup__repo">
            {repoLabel}
            {repoInput}
            <span className="card__note">
              {i18n.t("memory:backup.emptyHint")}
            </span>
          </div>
        </Card>
      )}
      <Card title={t("memorySection.pushTitle")}>
        <Field
          label={t("memorySection.pushWhen")}
          hint={t(
            `memorySection.pushHint.${push ?? app?.memory?.push ?? "manual"}`
          )}
          stack
        >
          <Select
            label={t("memorySection.pushWhen")}
            value={push ?? app?.memory?.push ?? "manual"}
            options={[
              { value: "manual", label: t("memorySection.pushByHand") },
              { value: "on-stop", label: t("memorySection.pushOnStop") },
              { value: "auto", label: t("memorySection.pushAuto") },
            ]}
            onChange={(value) => setPush(value as PushMode)}
          />
        </Field>
      </Card>
      <Card
        title={i18n.t("memory:backup.fileTitle")}
        hint={i18n.t("memory:backup.exportHint")}
        action={
          <>
            <Button
              disabled={exported?.state === "busy"}
              onClick={() => void exportFile()}
            >
              {exported?.state === "busy" ? (
                <>
                  <Spinner label={i18n.t("memory:backup.exporting")} />
                  {i18n.t("memory:backup.exporting")}
                </>
              ) : (
                i18n.t("memory:backup.export")
              )}
            </Button>
            <Button onClick={() => setRestoring(true)}>
              {i18n.t("memory:backup.restore")}
            </Button>
          </>
        }
      >
        <span className="card__note">
          {hasBackup ? (
            <>
              {i18n.t("memory:backup.fileName")}{" "}
              <code className="mono">{backupState?.export_name ?? ""}</code>
            </>
          ) : (
            i18n.t("memory:backup.fileWithoutRepo")
          )}
        </span>
        {exported?.state === "done" && (
          <StatusText variant="form-ok" as="span" role="status">
            <Check className="ic" weight="bold" aria-hidden="true" />{" "}
            {i18n.t("memory:backup.exported", { name: exported.name })}
          </StatusText>
        )}
        {exported?.state === "error" && (
          <StatusText variant="form-error" as="span" role="alert">
            {exported.reason}
          </StatusText>
        )}
        <Disclosure ruled summary={i18n.t("memory:backup.folderTitle")}>
          <Field label={i18n.t("memory:backup.folder")} stack>
            <input
              className="padd__input mono"
              aria-label={i18n.t("memory:backup.folder")}
              autoComplete="off"
              data-bwignore
              placeholder="~/Sync/chassis"
              value={backupDir ?? backupState?.backup_dir ?? ""}
              onChange={(event) => setBackupDir(event.target.value)}
            />
          </Field>
          <p className="card__note">{i18n.t("memory:backup.folderHint")}</p>
        </Disclosure>
      </Card>
      <Card
        title={t("memorySection.extractionTitle")}
        hint={t("memorySection.extractionHint")}
        action={
          <Switch
            label={t("memorySection.extractionOn")}
            checked={extractionValue === "on"}
            onChange={(on) => setExtraction(on ? "on" : "off")}
          />
        }
      >
        <div className="card__grid">
          <Field label={t("memorySection.extractionConnection")} stack>
            <Select
              label={t("memorySection.extractionConnection")}
              value={connectionValue}
              options={connectionOptions}
              onChange={(value) => {
                setExtConnection(value);
                setExtModel(
                  cheapestModel(
                    usable.find((item) => item.id === value)?.models ?? []
                  )
                );
              }}
            />
          </Field>
          <Field label={t("memorySection.extractionModel")} stack>
            <ModelPicker
              variant="single"
              label={t("memorySection.extractionModel")}
              value={modelValue}
              options={modelPickerOptions(picked, modelChoices).map((option) =>
                option.value === modelValue && effort
                  ? {
                      ...option,
                      label: `${option.label} · ${t("memorySection.extractionEffort", { level: effortLabel(effort) })}`,
                    }
                  : option
              )}
              disabled={connectionValue === ""}
              onChange={setExtModel}
            />
          </Field>
        </div>
      </Card>
      {app?.memory?.remote && (
        <Disclosure summary={t("memorySection.advanced")}>
          <p className="card__note">{t("memorySection.theMemoryOfChassis")}</p>
          <Field label={t("common:general.remote")} stack>
            <input
              className="padd__input mono"
              aria-label={t("common:general.remote")}
              autoComplete="off"
              data-bwignore
              placeholder="git@host:me/chassis-memory.git"
              value={remote ?? app?.memory?.remote ?? ""}
              onChange={(event) => setRemote(event.target.value)}
            />
          </Field>
          <p className="card__note" aria-live="polite">
            {memoryStatus}
          </p>
          <div>
            <Button
              disabled={
                checking || !userSync?.remote || !(effectiveUnpushed ?? 0)
              }
              onClick={() => void pushUser()}
            >
              {t("common:general.push")}
            </Button>
          </div>
        </Disclosure>
      )}
      {restoring && (
        <RestoreMemoryDialog
          initialSource={backupState?.backup}
          onRestored={() => loadBackup()}
          onClose={() => setRestoring(false)}
        />
      )}
    </SettingsSectionFrame>
  );
}
