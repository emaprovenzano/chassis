import "./ProviderModal.scss";
import { useEffect, useId, useRef, useState } from "react";
import {
  defaultEffort,
  effortLabel,
  effortOptions,
  fetchPresets,
  keyringStatus,
  listHarnesses,
  refreshConnectionModels,
  connectionSecretStatus,
  saveConnection,
  setConnectionSecret,
} from "@/services/SessionsService";
import { ArrowsClockwise } from "@phosphor-icons/react";
import type { ProviderPreset } from "@/globals/ts/types/DataInterfaces";
import type {
  HarnessUpdate,
  KeyringStatus,
  ConnectionInfo,
} from "@/globals/ts/types/ResInterfaces";
import { putSettings } from "@/services/SettingsService";
import { useTranslation } from "react-i18next";
import i18n from "@/libs/lang/i18n";
import ModalHeader from "@/components/ui/modalHeader/ModalHeader";
import ModelPicker from "@/components/ui/modelPicker/ModelPicker";
import KeySource from "@/components/settings/keySource/KeySource";
import { connectionMessage } from "@/utils/ProviderMessagesUtils";
import ColorField from "@/components/ui/colorField/ColorField";
import { isHexColor } from "@/utils/ColorUtils";
import { modelPickerOptions } from "@/services/ConnectionsModelOptionsService";
import { policyOnly } from "@/services/ConnectionsCapabilitiesService";
import { harnessLabel } from "@/utils/HarnessUtils";
import Select from "@/components/ui/select/Select";
import Field from "@/components/ui/field/Field";
import IconButton from "@/components/ui/iconButton/IconButton";
import Spinner from "@/components/ui/spinner/Spinner";
import Button from "@/components/ui/button/Button";
import Modal from "@/components/ui/modal/Modal";
import StatusText from "@/components/ui/statusText/StatusText";
import StatusDot from "@/components/ui/statusDot/StatusDot";
import Hint from "@/components/ui/hint/Hint";
import Banner from "@/components/ui/banner/Banner";
import LoginStatus from "@/components/ui/loginStatus/LoginStatus";
import { loginStateOf } from "@/utils/LoginUtils";
import type { HarnessInfo } from "@/globals/ts/types/DataInterfaces";
import { runHarnessUpdate } from "@/services/HarnessUpdatesService";
import { showSuccessToast } from "@/utils/feedback/ToastUtils";
import { errorText } from "@/services/ApiErrorService";

interface ProviderModalProps {
  connection: ConnectionInfo;
  /** The badge colour the connection has now. */
  color: string;
  onCancel: () => void;
  /** The models were asked of the agent again: the caller re-reads the connection list. */
  onRefreshed?: () => void;
  /** Saved: the caller re-reads the connection list, so the table and every dropdown follow. */
  onSaved: () => void;
  /** The last update check of this connection's CLI, from the section's own read. */
  update?: HarnessUpdate | null;
}

function sameModels(a: string[], b: string[]): boolean {
  if (a.length !== b.length) {
    return false;
  }
  const left = [...a].sort();
  const right = [...b].sort();
  return left.every((model, index) => model === right[index]);
}

/**
 * Edit one connection: its badge colour on one row with an editable hex field, the models
 * it offers in the shared ModelPicker, and its engine with the docs link. Nothing is written until
 * Salva, and Salva stays disabled until something changed and at least one model is checked.
 */
export default function ProviderModal({
  connection,
  color,
  onCancel,
  onRefreshed,
  onSaved,
  update: initialUpdate = null,
}: ProviderModalProps) {
  const { t } = useTranslation("settings");
  const titleId = useId();
  // What "Refresh models" answered, until a newer connection arrives from the caller.
  const [refreshed, setRefreshed] = useState<ConnectionInfo | null>(null);
  const live = refreshed ?? connection;
  const [refresh, setRefresh] = useState<
    | { kind: "idle" }
    | { kind: "running" }
    | { kind: "done"; count: number; changed: boolean }
    | { kind: "error"; message: string }
  >({ kind: "idle" });
  const [hex, setHex] = useState(color);
  const [picked, setPicked] = useState<string[]>(connection.models);
  const [pickedModel, setPickedModel] = useState<string | null>(
    connection.default_model ?? null
  );
  const [pickedEffort, setPickedEffort] = useState<string | null>(
    connection.default_effort ?? null
  );
  // The agent's own login (a subscription connection only: an API key has no such login).
  const [harness, setHarness] = useState<HarnessInfo | null>(null);
  //: Whether this connection's CLI has an update, and the state of an update run.
  const [update, setUpdate] = useState<HarnessUpdate | null>(initialUpdate);
  const [updating, setUpdating] = useState(false);
  const [updateError, setUpdateError] = useState<string | null>(null);
  /** Stops the update poll when the modal closes; the run keeps going on the server. */
  const updateAbort = useRef<AbortController | null>(null);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  // One "Sostituisci chiave" field, the preset read-only, MiMo's cluster selectable.
  const [replacing, setReplacing] = useState(false);
  const [keyValue, setKeyValue] = useState("");
  const [variable, setVariable] = useState("");
  const [keyring, setKeyring] = useState<KeyringStatus>({
    available: true,
    kind: null,
    reason: null,
  });
  const [presets, setPresets] = useState<ProviderPreset[]>([]);
  const [endpointUrl, setEndpointUrl] = useState<string | null>(
    connection.endpoint ?? null
  );
  /** The live answer of the probe child: can the key be resolved right now? */
  const [keyStatus, setKeyStatus] = useState<{
    ok: boolean;
    case: string | null;
    details: string | null;
  } | null>(null);

  useEffect(() => {
    keyringStatus().then(setKeyring, () =>
      setKeyring({
        available: false,
        kind: "no_backend",
        reason: t("shared.theKeyringCannotBe"),
      })
    );
    if (!connection.endpoint && !connection.secret_source) {
      listHarnesses().then(
        (rows) =>
          setHarness(rows.find((row) => row.id === connection.harness) ?? null),
        () => setHarness(null)
      );
    }
    fetchPresets().then(
      (rows) => {
        setPresets(rows);
        // 13b: the preset's variable, when it exists here, prefills the variable field.
        const match = rows.find((item) =>
          item.endpoints.some(
            (endpoint) => endpoint.url === connection.endpoint
          )
        );
        if (match?.env_found) {
          setVariable(match.env);
        }
      },
      () => setPresets([])
    );
    // The connection does not change while the modal is open: one read, on mount.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Closing the modal stops the poll: the run keeps going on the server, and reopening the modal
  // shows its state from the section's read.
  useEffect(() => () => updateAbort.current?.abort(), []);

  useEffect(() => {
    if (!connection.secret_source) {
      return;
    }
    let active = true;
    connectionSecretStatus(connection.id).then(
      (status) =>
        active &&
        setKeyStatus({
          ok: status.ok,
          case: status.case,
          details: status.details,
        }),
      () =>
        active &&
        setKeyStatus({
          ok: false,
          case: "failed",
          details: i18n.t("settings:providerModal.theKeyCouldNot"),
        })
    );
    return () => {
      active = false;
    };
  }, [connection.id, connection.secret_source, replacing]);

  /** The preset this provider comes from, when its URL is one of the known ones (12e). */
  const preset =
    presets.find((item) =>
      item.endpoints.some((endpoint) => endpoint.url === connection.endpoint)
    ) ?? null;
  const endpointMoved =
    endpointUrl !== null && endpointUrl !== connection.endpoint;
  const variableValue = variable;
  const usingVariable = variableValue.trim().length > 0;
  const keyReady = keyValue.trim().length > 0 || usingVariable;
  const keyChanged = replacing && keyReady;
  const validHex = isHexColor(hex);
  // What the agent lists now; the saved list still answers an agent never asked.
  const offered = live.offered_models ?? live.available_models ?? live.models;
  // The selection follows the agent: a model it no longer offers is unchecked, and saving drops it.
  const models = picked.filter((model) => offered.includes(model));
  const unavailable = connection.models.filter(
    (model) => !offered.includes(model)
  );
  // A default that is no longer among the checked models, or no longer offered, is not replaced
  // by another one: the field stays empty until the user picks. A connection that never
  // had a default shows the first model and saves none.
  const defaultGone =
    pickedModel !== null &&
    !(models.includes(pickedModel) && offered.includes(pickedModel));
  const defaultChoices = models.filter((model) => offered.includes(model));
  const defaultModel = defaultGone
    ? ""
    : (pickedModel ?? defaultChoices[0] ?? "");
  const defaultEfforts = effortOptions(
    [connection],
    connection.id,
    defaultModel ?? ""
  );
  const defaultEffortShown = defaultEffort(defaultEfforts, pickedEffort);
  const defaultsChanged =
    (pickedModel ?? "") !== (connection.default_model ?? "") ||
    (pickedEffort ?? "") !== (connection.default_effort ?? "") ||
    (!!connection.default_effort &&
      defaultEffortShown !== connection.default_effort);
  const changed =
    defaultsChanged ||
    hex.toLowerCase() !== color.toLowerCase() ||
    !sameModels(models, connection.models) ||
    keyChanged ||
    endpointMoved;
  // The agent's login, newest answer first: a failed listing beats the offline status command.
  const loginState = loginStateOf(live.login_state ? live : (harness ?? live));
  // Only a listing that failed for the login hides the models; an expired status command is a hint.
  const blocked = Boolean(live.login_state);
  const loginCommand = live.login_hint || harness?.login_hint || "";
  const canSave =
    changed && models.length > 0 && !defaultGone && validHex && !saving;

  async function refreshModels() {
    setRefresh({ kind: "running" });
    try {
      const next = await refreshConnectionModels(connection.id);
      const before =
        live.offered_models ?? live.available_models ?? live.models;
      const after = next.offered_models ?? next.available_models ?? next.models;
      setRefreshed(next);
      setRefresh({
        kind: "done",
        count: after.length,
        changed: !sameModels(before, after),
      });
      onRefreshed?.();
    } catch (cause) {
      setRefresh({
        kind: "error",
        message:
          cause instanceof Error && cause.message
            ? cause.message
            : t("providerModal.couldNotRefresh"),
      });
    }
  }

  async function updateCli() {
    if (!update || updating) {
      return;
    }
    const controller = new AbortController();
    updateAbort.current = controller;
    setUpdating(true);
    setUpdateError(null);
    try {
      const row = await runHarnessUpdate(update.harness, controller.signal);
      if (controller.signal.aborted) {
        return;
      }
      if (row.status === "done") {
        // The banner goes away; the server asks the agent for its models and the new list
        // arrives with the connection.
        setRefreshed(null);
        showSuccessToast(
          t("providerModal.done", { agent: row.label || live.harness_label })
        );
        setUpdate({ ...row, available: false });
        onRefreshed?.();
      } else {
        setUpdate(row);
      }
    } catch (cause) {
      if (!controller.signal.aborted) {
        setUpdateError(
          errorText(
            cause,
            t("providerModal.failed", { agent: live.harness_label })
          )
        );
      }
    } finally {
      if (updateAbort.current === controller) {
        updateAbort.current = null;
      }
      if (!controller.signal.aborted) {
        setUpdating(false);
      }
    }
  }

  async function save() {
    if (!canSave) {
      return;
    }
    setSaving(true);
    setError(null);
    try {
      if (keyChanged) {
        await setConnectionSecret(connection.id, {
          // 12c: a pasted key goes to the keyring; with none, the preset's own variable is named.
          secret: keyValue.trim()
            ? { keyring: connection.id }
            : { keyring: connection.id, env_name: variableValue.trim() },
          ...(keyValue.trim() ? { key: keyValue.trim() } : {}),
        });
      }
      await saveConnection({
        id: connection.id,
        models,
        ...(defaultsChanged
          ? {
              default_model: defaultModel ?? "",
              default_effort: defaultEffortShown,
            }
          : {}),
        ...(endpointMoved ? { endpoint: endpointUrl } : {}),
      });
      if (hex.toLowerCase() !== color.toLowerCase()) {
        await putSettings({
          appearance: {
            connection_colors: { [connection.id]: hex.toLowerCase() },
          },
        });
      }
      onSaved();
    } catch (cause) {
      setError(
        cause instanceof Error && cause.message
          ? cause.message
          : t("shared.couldNotSave")
      );
    } finally {
      setSaving(false);
    }
  }

  return (
    <Modal variant="action" onClose={onCancel} aria-labelledby={titleId}>
      <ModalHeader
        title={t("shared.edit", { label: connection.label })}
        titleId={titleId}
        onClose={onCancel}
      />
      <div className="modal__body form-rows">
        {/* One row: the picker and the editable hex field side by side. */}
        <Field label={t("providerModal.badgeColor")}>
          <ColorField
            value={hex}
            onChange={setHex}
            label={t("providerModal.badgeColor")}
            fallback={color}
          />
        </Field>

        <div className="provider-models__head">
          <h3 className="settings-subhead">{t("common:general.models")}</h3>
          <IconButton
            aria-label={t("providerModal.refresh")}
            title={t("providerModal.refresh")}
            disabled={refresh.kind === "running"}
            aria-busy={refresh.kind === "running"}
            onClick={() => void refreshModels()}
          >
            {refresh.kind === "running" ? (
              <Spinner label={t("providerModal.refreshing")} />
            ) : (
              <ArrowsClockwise className="ic" aria-hidden="true" />
            )}
          </IconButton>
        </div>
        {blocked ? (
          <Banner variant="warn" role="status">
            {t("common:login.invalid", { agent: live.harness_label })}{" "}
            <LoginStatus
              state={loginState}
              command={loginCommand}
              kind={harness?.login_kind}
              detail={harness?.login_detail}
            />
          </Banner>
        ) : (
          harness && (
            <Hint>
              <LoginStatus
                state={loginStateOf(harness)}
                expires={harness.login_expires}
                command={harness.login_hint}
                kind={harness.login_kind}
                detail={harness.login_detail}
              />
            </Hint>
          )
        )}
        {update && (update.available || update.status === "failed") && (
          <Banner
            variant="info"
            role="status"
            title={t("providerModal.available", {
              installed: update.installed ?? "?",
              latest: update.latest ?? "?",
            })}
            actionInline
            action={
              updating || update.status === "running" ? (
                <span className="provider-update__running">
                  <Spinner label={t("providerModal.updating")} />
                  {t("providerModal.updating")}
                </span>
              ) : update.method === "unknown" ||
                update.method === "npm_admin" ? undefined : (
                <Button
                  size="sm"
                  disabled={updating}
                  onClick={() => void updateCli()}
                >
                  {t("providerModal.updateNow")}
                </Button>
              )
            }
          >
            {update.method === "npm_admin" ? (
              <>
                <div>
                  {t("providerModal.adminInstall", {
                    agent: live.harness_label,
                  })}
                </div>
                <code className="mono">{update.command.join(" ")}</code>
              </>
            ) : (
              update.command.length > 0 && (
                <>
                  {t("providerModal.orRun")}{" "}
                  <code className="mono">{update.command.join(" ")}</code>
                </>
              )
            )}
          </Banner>
        )}
        {(updateError || update?.status === "failed") && (
          <StatusText
            variant="form-error"
            role="alert"
            className="provider-update__error"
          >
            {updateError ??
              t("providerModal.failed", { agent: live.harness_label })}
            {update?.log_path && (
              <>
                {" "}
                <span className="mono">
                  {t("providerModal.log", { path: update.log_path })}
                </span>
              </>
            )}
          </StatusText>
        )}
        {refresh.kind === "done" && (
          <StatusText variant="form-ok" role="status">
            {t("providerModal.updated", { count: refresh.count })}
            {refresh.changed ? "" : ` ${t("providerModal.noChange")}`}
          </StatusText>
        )}
        {refresh.kind === "error" && (
          <StatusText variant="form-error" role="alert">
            {refresh.message}
          </StatusText>
        )}
        {!blocked && (
          <>
            {live.models_stale && (
              <Hint>{t("common:general.theModelListWas")}</Hint>
            )}
            <ModelPicker
              models={offered}
              selected={models}
              onChange={setPicked}
              unavailable={unavailable}
              labels={live.model_labels}
              sections={live.model_sections}
              label={t("shared.modelsOf", { label: connection.label })}
            />
            {unavailable.length > 0 && (
              <StatusText variant="form-ok" role="status">
                {t("providerModal.modelsGone", {
                  agent: live.harness_label,
                  count: unavailable.length,
                })}
              </StatusText>
            )}
            {models.length === 0 && (
              <StatusText variant="form-error" role="alert">
                {t("providerModal.checkAtLeastOne")}
              </StatusText>
            )}

            {models.length > 0 && (
              <>
                <h3 className="settings-subhead">
                  {t("providerModal.newSessions")}
                </h3>
                <Field
                  label={t("providerModal.defaultModel")}
                  error={
                    defaultGone ? t("common:general.thisModelIsNo") : undefined
                  }
                >
                  <ModelPicker
                    variant="single"
                    label={t("providerModal.defaultModel")}
                    value={defaultModel ?? ""}
                    placeholder={
                      defaultGone ? t("common:general.chooseAModel") : undefined
                    }
                    options={modelPickerOptions(live, defaultChoices)}
                    onChange={(next) => {
                      setPickedModel(next);
                      setPickedEffort(null);
                    }}
                  />
                </Field>
                {defaultEfforts.length > 1 && (
                  <Field label={t("providerModal.defaultEffort")}>
                    <Select
                      label={t("providerModal.defaultEffort")}
                      value={defaultEffortShown}
                      options={defaultEfforts.map((item) => ({
                        value: item,
                        label: effortLabel(item),
                      }))}
                      onChange={setPickedEffort}
                    />
                  </Field>
                )}
              </>
            )}
          </>
        )}

        <h3 className="settings-subhead">{t("providerModal.information")}</h3>
        <Field label={t("shared.harness")}>
          <span>{harnessLabel(connection)}</span>
        </Field>
        {preset && (
          <>
            <Field label={t("providerModal.provider")}>
              <span>{preset.label}</span>
            </Field>
            {preset.endpoints.length > 1 ? (
              <Field label={t("shared.endpoint")}>
                <Select
                  label={t("shared.endpoint")}
                  value={endpointUrl ?? preset.endpoints[0].url}
                  options={preset.endpoints.map((endpoint) => ({
                    value: endpoint.url,
                    label: endpoint.label,
                  }))}
                  onChange={setEndpointUrl}
                />
              </Field>
            ) : (
              <Field label={t("shared.serverUrl")}>
                <span className="settings-provider__source">
                  {connection.endpoint}
                </span>
              </Field>
            )}
          </>
        )}
        {connection.docs_url && (
          <Hint>
            <a
              className="settings-link"
              href={connection.docs_url}
              target="_blank"
              rel="noreferrer"
            >
              {t("providerModal.documentation")}
            </a>
          </Hint>
        )}
        {policyOnly(connection) && (
          <Hint>
            {t("providerModal.runsWithYourOwn", { label: connection.label })}
          </Hint>
        )}
        {connection.secret_source && (
          <>
            <h3 className="settings-subhead">{t("providerModal.key")}</h3>
            <Field label={t("providerModal.source")}>
              <span className="settings-provider__source">
                {connection.secret_source === "command"
                  ? (connection.secret_command ?? "")
                  : t("providerModal.keyring")}
              </span>
            </Field>
            {/* The live answer of the probe: the key is there, or the command failed (11c). */}
            {keyStatus !== null && (
              <p className="keysrc__status" role="status">
                <StatusDot ok={keyStatus.ok} />
                {keyStatus.ok
                  ? t("providerModal.keyPresent")
                  : (connectionMessage(keyStatus.case) ??
                    t("providerModal.theKeyIsNot"))}
              </p>
            )}
            {!replacing && (
              <div className="settings-actions settings-actions--start">
                <Button size="sm" onClick={() => setReplacing(true)}>
                  {t("providerModal.replaceTheKey")}
                </Button>
              </div>
            )}
            {replacing && (
              <KeySource
                keyValue={keyValue}
                onKey={setKeyValue}
                variable={variableValue}
                onVariable={setVariable}
                envFound={preset?.env_found ? preset.env : null}
                keyringAvailable={keyring.available}
                keyringKind={keyring.kind}
                keyringReason={keyring.reason}
              />
            )}
          </>
        )}
        {error && (
          <StatusText variant="form-error" role="alert">
            {error}
          </StatusText>
        )}
      </div>
      <footer className="modal-acts">
        <Button onClick={onCancel}>{t("common:general.cancel")}</Button>
        <Button
          variant="primary"
          disabled={!canSave}
          onClick={() => void save()}
        >
          {saving ? t("shared.saving") : t("common:general.save")}
        </Button>
      </footer>
    </Modal>
  );
}
