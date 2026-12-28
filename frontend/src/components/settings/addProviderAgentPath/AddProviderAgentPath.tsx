import { useEffect, useId, useState } from "react";
import { checkConnection, saveConnection } from "@/services/SessionsService";
import type { HarnessInfo } from "@/globals/ts/types/DataInterfaces";
import type {
  ConnectionCheck,
  ConnectionInfo,
} from "@/globals/ts/types/ResInterfaces";
import { useTranslation } from "react-i18next";
import i18n from "@/libs/lang/i18n";
import ModelPicker from "@/components/ui/modelPicker/ModelPicker";
import ProviderModalFrame from "@/components/settings/providerModalFrame/ProviderModalFrame";
import Button from "@/components/ui/button/Button";
import StatusText from "@/components/ui/statusText/StatusText";
import EmptyState from "@/components/ui/emptyState/EmptyState";
import Spinner from "@/components/ui/spinner/Spinner";

interface AddProviderAgentPathProps {
  row: HarnessInfo;
  onCancel: () => void;
  onSaved: (connection: ConnectionInfo) => void;
  onBack: () => void;
}

/**
 * A harness on its own sign-in: check it first, one plain sentence with the details behind a toggle,
 * then its own models, all unchecked, Salva waits for one.
 */
export default function AddProviderAgentPath({
  row,
  onCancel,
  onSaved,
  onBack,
}: AddProviderAgentPathProps) {
  const { t } = useTranslation("settings");
  const titleId = useId();
  const [check, setCheck] = useState<ConnectionCheck | null>(null);
  const [checking, setChecking] = useState(true);
  const [showDetails, setShowDetails] = useState(false);
  const [wanted, setWanted] = useState<string[]>([]);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    checkConnection(row.id).then(
      (result) => {
        if (active) {
          setCheck(result);
          setChecking(false);
        }
      },
      (cause: unknown) => {
        if (!active) {
          return;
        }
        setCheck({
          id: row.id,
          ok: false,
          error: i18n.t("settings:addProviderAgentPath.doesNotAnswer", {
            label: row.label,
          }),
          details: cause instanceof Error ? cause.message : null,
          label: row.label,
          harness: row.id,
          models: [],
        });
        setChecking(false);
      }
    );
    return () => {
      active = false;
    };
  }, [row.id, row.label]);

  async function save() {
    setSaving(true);
    setError(null);
    try {
      const connection = await saveConnection({
        id: row.id,
        harness: row.id,
        label: row.label,
        models: wanted,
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

  const models = check?.models ?? [];
  const ready = check?.ok === true;

  return (
    <ProviderModalFrame
      title={t("shared.addConnection")}
      step={{ n: 2, total: 2 }}
      titleId={titleId}
      onClose={onCancel}
      onBack={onBack}
      footer={
        <>
          <Button onClick={onCancel}>{t("common:general.cancel")}</Button>
          <Button
            variant="primary"
            disabled={saving || !ready || wanted.length === 0}
            onClick={() => void save()}
          >
            {saving ? t("shared.saving") : t("common:general.save")}
          </Button>
        </>
      }
    >
      {checking && (
        <EmptyState
          tone="loading"
          icon={
            <Spinner
              label={t("addProviderAgentPath.checking", { label: row.label })}
            />
          }
        >
          {t("addProviderAgentPath.checking", { label: row.label })}
        </EmptyState>
      )}
      {!checking && check?.ok && (
        <>
          <StatusText variant="form-ok">
            {t("addProviderAgentPath.answers", { label: check.label })}
          </StatusText>
          <ModelPicker
            models={models}
            selected={wanted}
            onChange={setWanted}
            labels={check.model_labels}
            label={t("shared.modelsOf", { label: row.label })}
            empty={t("addProviderAgentPath.thisAgentListsNo")}
          />
        </>
      )}
      {!checking && check && !check.ok && (
        <>
          <StatusText variant="form-error">
            {check.error ??
              t("addProviderAgentPath.doesNotAnswer", { label: row.label })}
          </StatusText>
          {check.details && (
            <>
              <Button
                size="sm"
                aria-expanded={showDetails}
                onClick={() => setShowDetails((open) => !open)}
              >
                {t("shared.details")}
              </Button>
              {showDetails && (
                <pre className="provider-check__details">{check.details}</pre>
              )}
            </>
          )}
        </>
      )}
      {error && (
        <StatusText variant="form-error" role="alert">
          {error}
        </StatusText>
      )}
    </ProviderModalFrame>
  );
}
