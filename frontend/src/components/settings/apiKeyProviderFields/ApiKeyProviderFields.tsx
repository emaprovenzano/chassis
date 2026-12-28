import "./ApiKeyProviderFields.scss";
import { useTranslation } from "react-i18next";
import Select from "@/components/ui/select/Select";
import type { ProviderPreset } from "@/globals/ts/types/DataInterfaces";
import Field from "@/components/ui/field/Field";
import Banner from "@/components/ui/banner/Banner";

interface ApiKeyProviderFieldsProps {
  presets: ProviderPreset[] | null;
  presetId: string;
  onPreset: (id: string) => void;
  endpointId: string | null;
  onEndpoint: (id: string) => void;
  customUrl: string;
  onCustomUrl: (url: string) => void;
  /** The "another address" id: the URL field and its note appear for it. */
  customId: string;
}

/**
 * Step 2 of the API-key path: the provider of the API. The presets come from the
 * backend; MiMo has a cluster select; "Altro" asks for the address and says which one it wants.
 */
export default function ApiKeyProviderFields({
  presets,
  presetId,
  onPreset,
  endpointId,
  onEndpoint,
  customUrl,
  onCustomUrl,
  customId,
}: ApiKeyProviderFieldsProps) {
  const { t } = useTranslation("settings");
  const preset = (presets ?? []).find((item) => item.id === presetId) ?? null;
  const endpoint =
    preset?.endpoints.find((item) => item.id === endpointId) ??
    preset?.endpoints[0];
  return (
    <>
      <Field
        label={
          <>
            <span className="step-label__n" aria-hidden="true">
              2.
            </span>
            {t("apiKeyProviderFields.chooseTheProviderOf")}
          </>
        }
        labelClassName="step-label"
      >
        <Select
          label={t("apiKeyProviderFields.chooseTheProviderOf")}
          value={presetId}
          options={[
            {
              value: "",
              label: t("apiKeyProviderFields.chooseAProvider"),
              disabled: true,
            },
            ...(presets ?? []).map((item) => ({
              value: item.id,
              label: item.label,
            })),
            {
              value: customId,
              label: t("apiKeyProviderFields.otherCustomAddress"),
            },
          ]}
          onChange={onPreset}
        />
      </Field>
      {preset && preset.endpoints.length > 1 && (
        <Field label={t("shared.endpoint")}>
          <Select
            label={t("shared.endpoint")}
            value={endpoint?.id ?? ""}
            options={preset.endpoints.map((item) => ({
              value: item.id,
              label: item.label,
            }))}
            onChange={onEndpoint}
          />
        </Field>
      )}
      {presetId === customId && (
        <Field
          label={t("shared.serverUrl")}
          hint={
            <Banner variant="warn">
              {t("apiKeyProviderFields.itNeedsTheAnthropic")}
            </Banner>
          }
        >
          <input
            className="padd__input mono"
            aria-label={t("shared.serverUrl")}
            spellCheck={false}
            autoComplete="off"
            data-bwignore
            placeholder="https://api.example.com/anthropic"
            value={customUrl}
            onChange={(event) => onCustomUrl(event.target.value)}
          />
        </Field>
      )}
    </>
  );
}
