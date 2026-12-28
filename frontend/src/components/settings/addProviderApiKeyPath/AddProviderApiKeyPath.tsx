import { useEffect, useId, useMemo, useState } from "react";
import {
  fetchPresets,
  keyringStatus,
  saveConnection,
} from "@/services/SessionsService";
import type {
  HarnessInfo,
  ProviderPreset,
} from "@/globals/ts/types/DataInterfaces";
import type { SecretRef } from "@/globals/ts/types/ReqInterfaces";
import type {
  KeyringStatus,
  ConnectionInfo,
} from "@/globals/ts/types/ResInterfaces";
import { useTranslation } from "react-i18next";
import i18n from "@/libs/lang/i18n";
import ApiKeyModels from "@/components/settings/apiKeyModels/ApiKeyModels";
import ApiKeyProviderFields from "@/components/settings/apiKeyProviderFields/ApiKeyProviderFields";
import KeySource from "@/components/settings/keySource/KeySource";
import ProviderModalFrame from "@/components/settings/providerModalFrame/ProviderModalFrame";
import { isVariableName, looksLikeKey } from "@/utils/ProviderKeyUtils";
import { slugFor } from "@/utils/SlugUtils";
import Field from "@/components/ui/field/Field";
import Button from "@/components/ui/button/Button";
import StatusText from "@/components/ui/statusText/StatusText";

interface AddProviderApiKeyPathProps {
  /** The harness that takes another server (``supports_endpoint``). */
  harness: HarnessInfo;
  onCancel: () => void;
  onSaved: (connection: ConnectionInfo) => void;
  onBack: () => void;
}

/** The "another address" choice of the connection select. */
const CUSTOM = "custom";

/**
 * A server with an API key (12b–12d, 13b): five numbered steps. The key is pasted once
 * and goes to the OS keyring on Salva, or named as a variable of the user's shell, which Claude
 * Code reads itself.
 */
export default function AddProviderApiKeyPath({
  harness,
  onCancel,
  onSaved,
  onBack,
}: AddProviderApiKeyPathProps) {
  const { t } = useTranslation("settings");
  const titleId = useId();
  const [presets, setPresets] = useState<ProviderPreset[] | null>(null);
  const [keyring, setKeyring] = useState<KeyringStatus>({
    available: true,
    kind: null,
    reason: null,
  });
  const [label, setLabel] = useState("");
  const [presetId, setPresetId] = useState("");
  const [endpointId, setEndpointId] = useState<string | null>(null);
  const [customUrl, setCustomUrl] = useState("");
  const [keyValue, setKeyValue] = useState("");
  const [variable, setVariable] = useState("");
  const [picked, setPicked] = useState<string[]>([]);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    fetchPresets().then(
      (rows) => active && setPresets(rows),
      () => active && setPresets([])
    );
    keyringStatus().then(
      (status) => active && setKeyring(status),
      () =>
        active &&
        setKeyring({
          available: false,
          kind: "no_backend",
          reason: i18n.t("settings:shared.theKeyringCannotBe"),
        })
    );
    return () => {
      active = false;
    };
  }, []);

  const preset = useMemo(
    () => (presets ?? []).find((item) => item.id === presetId) ?? null,
    [presets, presetId]
  );
  const endpoint =
    preset?.endpoints.find((item) => item.id === endpointId) ??
    preset?.endpoints[0];
  const baseUrl =
    presetId === CUSTOM ? customUrl.trim() : (endpoint?.url ?? "");
  // 12d: the name follows the preset only while it is empty.
  const nameValue = label.trim() ? label : (preset?.label ?? "");
  // 13b: the preset's variable, when it exists here, is prefilled when the preset is chosen.
  const variableValue = variable;
  const usingVariable = variableValue.trim().length > 0;
  const variableBad =
    usingVariable &&
    (!isVariableName(variableValue) || looksLikeKey(variableValue));
  const sourceReady = keyValue.trim().length > 0 || usingVariable;

  /** The source of this form, as the probe and the save see it. */
  function source(): { key?: string; secret?: SecretRef } {
    if (keyValue.trim()) {
      return { key: keyValue.trim(), secret: { keyring: slugFor(nameValue) } };
    }
    if (usingVariable) {
      return { secret: { env_name: variableValue.trim() } };
    }
    return {};
  }

  const canSave =
    !saving &&
    nameValue.trim().length > 0 &&
    baseUrl.length > 0 &&
    sourceReady &&
    !variableBad &&
    picked.length > 0;

  async function save() {
    setSaving(true);
    setError(null);
    try {
      const id = slugFor(nameValue);
      const connection = await saveConnection({
        id,
        label: nameValue.trim(),
        harness: harness.id,
        endpoint: baseUrl,
        models: picked,
        secret: keyValue.trim()
          ? { keyring: id }
          : { keyring: id, env_name: variableValue.trim() },
        key: keyValue.trim() || null,
        new_connection: true,
      });
      onSaved(connection);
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

  function pickPreset(id: string) {
    const found = (presets ?? []).find((item) => item.id === id) ?? null;
    setPresetId(id);
    setEndpointId(found?.endpoints[0]?.id ?? null);
    setVariable(found?.env_found ? found.env : "");
    setPicked([]);
  }

  return (
    <ProviderModalFrame
      title={t("shared.addConnection")}
      note={t("shared.apiKey")}
      titleId={titleId}
      onClose={onCancel}
      onBack={onBack}
      footer={
        <>
          <Button onClick={onCancel}>{t("common:general.cancel")}</Button>
          <Button
            variant="primary"
            disabled={!canSave}
            onClick={() => void save()}
          >
            {saving ? t("shared.saving") : t("common:general.save")}
          </Button>
        </>
      }
    >
      <Field
        label={
          <>
            <span className="step-label__n" aria-hidden="true">
              1.
            </span>
            {t("addProviderApiKeyPath.nameThisConfiguration")}
          </>
        }
        wrap
        labelClassName="step-label"
      >
        <input
          className="padd__input"
          aria-label={t("addProviderApiKeyPath.nameThisConfiguration")}
          autoComplete="off"
          data-bwignore
          value={nameValue}
          onChange={(event) => setLabel(event.target.value)}
        />
      </Field>

      <ApiKeyProviderFields
        presets={presets}
        presetId={presetId}
        onPreset={pickPreset}
        endpointId={endpointId}
        onEndpoint={setEndpointId}
        customUrl={customUrl}
        onCustomUrl={setCustomUrl}
        customId={CUSTOM}
      />

      <Field
        label={
          <>
            <span className="step-label__n" aria-hidden="true">
              3.
            </span>
            {t("addProviderApiKeyPath.pasteTheApiKey")}
          </>
        }
        labelClassName="step-label"
      >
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
      </Field>

      <ApiKeyModels
        name={nameValue}
        baseUrl={baseUrl}
        canProbe={sourceReady && !variableBad}
        source={source}
        picked={picked}
        onPicked={setPicked}
      />

      {error && (
        <StatusText variant="form-error" role="alert">
          {error}
        </StatusText>
      )}
    </ProviderModalFrame>
  );
}
