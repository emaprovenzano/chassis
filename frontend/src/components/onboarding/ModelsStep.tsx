import { useState } from "react";
import { useTranslation } from "react-i18next";
import type { ConnectionInfo } from "@/globals/ts/types/ResInterfaces";
import { putAppSettings } from "@/services/ProjectsService";
import { saveConnection } from "@/services/SessionsService";
import Button from "@/components/ui/button/Button";
import Field from "@/components/ui/field/Field";
import Select from "@/components/ui/select/Select";
import ModelPicker from "@/components/ui/modelPicker/ModelPicker";
import Spinner from "@/components/ui/spinner/Spinner";
import {
  offeredModels,
  modelPickerOptions,
} from "@/services/ConnectionsModelOptionsService";
import { loginBlocked, loginStateOf } from "@/utils/LoginUtils";
import Banner from "@/components/ui/banner/Banner";
import LoginStatus from "@/components/ui/loginStatus/LoginStatus";
import StepShell from "./StepShell";

/** An agent (a connection) and one of its models. */
export interface AgentChoice {
  connection: string;
  model: string;
}

/** One agent select and its model select, both empty until the user chooses. */
function Pair({
  title,
  help,
  options,
  value,
  onChange,
}: {
  title: string;
  help: string;
  options: ConnectionInfo[];
  value: AgentChoice | null;
  onChange: (next: AgentChoice) => void;
}) {
  const { t } = useTranslation("onboarding");
  const connection = options.find((item) => item.id === value?.connection);
  const models = connection ? offeredModels(connection) : [];
  const model = value && models.includes(value.model) ? value.model : "";
  const loginGone =
    connection !== undefined && loginBlocked(loginStateOf(connection));
  return (
    <section className="onb-field">
      <span className="onb-field__label">{title}</span>
      <p className="onb-field__hint">{help}</p>
      <div className="onb-grid">
        <Field label={t("models.agent")} stack>
          <Select
            label={`${title}: ${t("models.agent")}`}
            placeholder={t("models.choose")}
            value={connection?.id ?? ""}
            options={options.map((item) => ({
              value: item.id,
              label: item.label,
            }))}
            onChange={(id) => onChange({ connection: id, model: "" })}
          />
        </Field>
        <Field label={t("models.model")} stack>
          {connection && loginGone ? (
            <Banner variant="warn" role="status">
              {t("common:login.invalid", { agent: connection.harness_label })}{" "}
              <LoginStatus
                state={loginStateOf(connection)}
                command={connection.login_hint ?? ""}
              />
            </Banner>
          ) : (
            <ModelPicker
              variant="single"
              label={`${title}: ${t("models.model")}`}
              placeholder={t("models.choose")}
              value={model}
              disabled={!connection}
              options={modelPickerOptions(connection)}
              onChange={(next) =>
                connection &&
                onChange({ connection: connection.id, model: next })
              }
            />
          )}
        </Field>
      </div>
    </section>
  );
}

/**
 * Step 4: which agent and model start a conversation, and which one writes the automatic memory
 * notes (Settings › Memory). Both are chosen from the agents linked in step 2, and both are
 * required: nothing is preselected. With no agent linked there is nothing to choose: the step
 * says where the two choices wait and goes on.
 */
export default function ModelsStep({
  linked,
  choice,
  onChoice,
  extraction,
  onExtraction,
  onBack,
  onNext,
}: {
  /** The connections of the agents checked in step 2. */
  linked: ConnectionInfo[];
  choice: AgentChoice | null;
  onChoice: (next: AgentChoice) => void;
  extraction: AgentChoice | null;
  onExtraction: (next: AgentChoice) => void;
  onBack: () => void;
  onNext: () => void;
}) {
  const { t } = useTranslation("onboarding");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  // No agent checked in step 3: the two choices are made later, in Settings.
  const none = linked.length === 0;
  const complete = (value: AgentChoice | null) => {
    const connection = value
      ? linked.find((item) => item.id === value.connection)
      : undefined;
    return Boolean(
      value && connection && offeredModels(connection).includes(value.model)
    );
  };
  const ok = none || (complete(choice) && complete(extraction));

  /** The default model becomes the connection's own default; the notes' agent goes to Settings › Memory. */
  async function next() {
    if (none) {
      onNext();
      return;
    }
    if (!choice || !extraction) {
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await saveConnection({
        id: choice.connection,
        default_model: choice.model,
      });
      await putAppSettings({
        memory: {
          extraction_connection: extraction.connection,
          extraction_model: extraction.model,
        },
      });
      onNext();
    } catch (cause) {
      setError(
        cause instanceof Error ? cause.message : t("models.couldNotSave")
      );
    } finally {
      setBusy(false);
    }
  }

  return (
    <StepShell
      error={error}
      left={<Button onClick={onBack}>{t("back")}</Button>}
      right={
        <Button
          variant="primary"
          disabled={busy || !ok}
          onClick={() => void next()}
        >
          {busy ? (
            <>
              <Spinner label={t("saving")} />
              {t("saving")}
            </>
          ) : (
            t("next")
          )}
        </Button>
      }
    >
      <div className="onb-head">
        <h2 className="onb-head__title">{t("models.title")}</h2>
        <p className="onb-head__text">{t("models.intro")}</p>
      </div>
      {none ? (
        <Banner variant="info" light>
          {t("models.noAgents")}
        </Banner>
      ) : (
        <>
          <Pair
            title={t("models.conversations")}
            help={t("models.conversationsHelp")}
            options={linked}
            value={choice}
            onChange={onChoice}
          />
          <Pair
            title={t("models.extraction")}
            help={t("models.extractionHelp")}
            options={linked}
            value={extraction}
            onChange={onExtraction}
          />
          {!ok && <p className="onb-note">{t("models.chooseBoth")}</p>}
        </>
      )}
    </StepShell>
  );
}
