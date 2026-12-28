import "./ApiKeyModels.scss";
import { useMemo, useState } from "react";
import { endpointModels, testEndpoint } from "@/services/SessionsService";
import type { SecretRef } from "@/globals/ts/types/ReqInterfaces";
import { useTranslation } from "react-i18next";
import ModelPicker from "@/components/ui/modelPicker/ModelPicker";
import { connectionMessage } from "@/utils/ProviderMessagesUtils";
import Field from "@/components/ui/field/Field";
import Button from "@/components/ui/button/Button";
import StatusText from "@/components/ui/statusText/StatusText";
import Hint from "@/components/ui/hint/Hint";
import Spinner from "@/components/ui/spinner/Spinner";
import StatusDot from "@/components/ui/statusDot/StatusDot";

export interface ProbeSource {
  key?: string;
  secret?: SecretRef;
}

interface ApiKeyModelsProps {
  /** The name the models belong to, for the picker's label. */
  name: string;
  baseUrl: string;
  /** Whether the form has a key or a variable: without one there is nothing to ask. */
  canProbe: boolean;
  /** The source the save will store: the probe must use the same one. */
  source: () => ProbeSource;
  /** The models the user checked: what Salva stores. */
  picked: string[];
  onPicked: (models: string[]) => void;
}

interface Answer {
  ok: boolean;
  case: string | null;
  details: string | null;
}

/**
 * Steps 4 and 5 of the API-key path: read the models, pick them, then test the
 * connection with the first checked one. Each action has its message right under it, and the raw
 * text of a failure stays behind "Dettagli".
 */
export default function ApiKeyModels({
  name,
  baseUrl,
  canProbe,
  source,
  picked,
  onPicked,
}: ApiKeyModelsProps) {
  const { t } = useTranslation("settings");
  const [offered, setOffered] = useState<string[] | null>(null);
  const [modelsMode, setModelsMode] = useState<"listed" | "typed" | null>(null);
  const [listing, setListing] = useState(false);
  const [typedModels, setTypedModels] = useState("");
  const [testing, setTesting] = useState(false);
  const [answer, setAnswer] = useState<Answer | null>(null);
  const [showDetails, setShowDetails] = useState(false);

  const typed = useMemo(
    () =>
      typedModels
        .split("\n")
        .map((line) => line.trim())
        .filter(Boolean),
    [typedModels]
  );
  const models = modelsMode === "typed" ? typed : (offered ?? []);
  const answerText = answer ? connectionMessage(answer.case) : null;

  async function readModels() {
    setListing(true);
    setAnswer(null);
    try {
      const result = await endpointModels({ base_url: baseUrl, ...source() });
      if (!result.ok) {
        setAnswer({
          ok: false,
          case: result.case ?? "failed",
          details: result.details ?? null,
        });
        setOffered(null);
        setModelsMode(null);
        return;
      }
      if (result.listing) {
        setOffered(result.models);
        onPicked([]);
        setModelsMode("listed");
      } else {
        // Nowhere to list from: the only place where the user types the names.
        setOffered(null);
        setModelsMode("typed");
        setTypedModels("");
        onPicked([]);
      }
    } catch (cause) {
      setAnswer({
        ok: false,
        case: "failed",
        details: cause instanceof Error ? cause.message : null,
      });
    } finally {
      setListing(false);
    }
  }

  async function test() {
    setTesting(true);
    setAnswer(null);
    try {
      const result = await testEndpoint({
        base_url: baseUrl,
        model: picked[0] ?? "",
        ...source(),
      });
      setAnswer({
        ok: result.ok,
        case: result.case ?? (result.ok ? "ok" : "failed"),
        details: result.details ?? null,
      });
    } catch (cause) {
      setAnswer({
        ok: false,
        case: "failed",
        details: cause instanceof Error ? cause.message : null,
      });
    } finally {
      setTesting(false);
    }
  }

  return (
    <>
      <Field
        label={
          <>
            <span className="step-label__n" aria-hidden="true">
              4.
            </span>
            {t("apiKeyModels.chooseTheModels")}
          </>
        }
        labelClassName="step-label"
      >
        <Button
          disabled={listing || !baseUrl || !canProbe}
          onClick={() => void readModels()}
        >
          {t("apiKeyModels.readTheModels")}
        </Button>
        {listing && <Spinner label={t("apiKeyModels.reading")} />}
      </Field>
      {modelsMode === "listed" && models.length > 0 && (
        <ModelPicker
          models={models}
          selected={picked}
          onChange={onPicked}
          label={t("shared.modelsOf", { label: name || baseUrl })}
        />
      )}
      {modelsMode === "typed" && (
        <>
          <Hint>{t("apiKeyModels.thisServerDoesNot")}</Hint>
          <Field label={t("apiKeyModels.modelsOnePerLine")} wrap>
            <textarea
              aria-label={t("apiKeyModels.modelsOnePerLine")}
              rows={3}
              value={typedModels}
              onChange={(event) => {
                const text = event.target.value;
                setTypedModels(text);
                onPicked(
                  text
                    .split("\n")
                    .map((line) => line.trim())
                    .filter(Boolean)
                );
              }}
            />
          </Field>
          {typed.length > 0 && (
            <ModelPicker
              models={typed}
              selected={picked}
              onChange={onPicked}
              label={t("shared.modelsOf", { label: name || baseUrl })}
            />
          )}
        </>
      )}
      {answer && !answer.ok && modelsMode === null && (
        <div className="settings-note" role="alert">
          <StatusText variant="form-error" as="span">
            {answerText}
          </StatusText>
          {answer.details && (
            <>
              <Button
                size="sm"
                aria-expanded={showDetails}
                onClick={() => setShowDetails((open) => !open)}
              >
                {t("shared.details")}
              </Button>
              {showDetails && (
                <pre className="provider-check__details">{answer.details}</pre>
              )}
            </>
          )}
        </div>
      )}

      <Field
        label={
          <>
            <span className="step-label__n" aria-hidden="true">
              5.
            </span>
            {t("apiKeyModels.checkTheConnection")}
          </>
        }
        labelClassName="step-label"
      >
        <Button
          disabled={testing || picked.length === 0}
          onClick={() => void test()}
        >
          {t("apiKeyModels.testTheConnection")}
        </Button>
        {testing && <Spinner label={t("apiKeyModels.testing")} />}
      </Field>
      {picked.length === 0 && <Hint>{t("apiKeyModels.chooseAtLeastOne")}</Hint>}
      {answer && (answer.ok || modelsMode !== null) && (
        <div className="settings-note" role="status">
          <span className="conn">
            <StatusDot ok={answer.ok} />
            {answer.ok
              ? t("apiKeyModels.connected")
              : t("apiKeyModels.notConnected")}
          </span>
          <StatusText as="span" variant={answer.ok ? "form-ok" : "form-error"}>
            {answerText}
          </StatusText>
          {answer.details && (
            <>
              <Button
                size="sm"
                aria-expanded={showDetails}
                onClick={() => setShowDetails((open) => !open)}
              >
                {t("shared.details")}
              </Button>
              {showDetails && (
                <pre className="provider-check__details">{answer.details}</pre>
              )}
            </>
          )}
        </div>
      )}
    </>
  );
}
