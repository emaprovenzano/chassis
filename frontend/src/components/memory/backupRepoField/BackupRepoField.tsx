import "./BackupRepoField.scss";
import { useEffect, useState, type ReactNode } from "react";
import { CheckCircle } from "@phosphor-icons/react";
import { useTranslation } from "react-i18next";
import type { BackupCheck } from "@/hooks/useBackupCheck";
import Spinner from "@/components/ui/spinner/Spinner";
import StatusText from "@/components/ui/statusText/StatusText";
import Tabs from "@/components/ui/tabs/Tabs";
import { fetchSshKey } from "@/services/MemoryService";
import {
  convertBackupUrl,
  protocolOf,
  type BackupProtocol,
} from "@/utils/BackupUrlUtils";

/**
 * The backup repository address: an HTTPS | SSH switch (a pasted address picks its tab; the other
 * tab rewrites a recognisable address, else only the placeholder and the hint change), and the
 * result of the reachability check. Used by the
 * onboarding's memory step and Settings › Memory.
 */
export default function BackupRepoField({
  id,
  value,
  onChange,
  check,
  locked = false,
  action,
}: {
  id: string;
  value: string;
  onChange: (url: string) => void;
  check: BackupCheck;
  /** Read-only until the person chooses to change it: not selectable, not focusable. */
  locked?: boolean;
  /** Beside the input (Settings: the pencil). */
  action?: ReactNode;
}) {
  const { t } = useTranslation("memory");
  // The last click holds for the address it left; typing or pasting another one hands the tab back
  // to what that address says.
  const [chosen, setChosen] = useState<{
    protocol: BackupProtocol;
    at: string | null;
  }>({ protocol: "https", at: null });
  const protocol =
    chosen.at === value
      ? chosen.protocol
      : (protocolOf(value) ?? chosen.protocol);
  const [hasKey, setHasKey] = useState<boolean | null>(null);
  useEffect(() => {
    if (locked || protocol !== "ssh" || hasKey !== null) return;
    fetchSshKey().then(
      (found) => setHasKey(found.present),
      () => undefined
    );
  }, [locked, protocol, hasKey]);
  function pick(next: BackupProtocol) {
    const converted = convertBackupUrl(value, next);
    if (converted !== null) onChange(converted);
    setChosen({ protocol: next, at: converted ?? value });
    check.reset();
  }
  const { state } = check;
  return (
    <div className="backup-field">
      {!locked && (
        <Tabs
          variant="segmented"
          className="backup-field__tabs"
          label={t("backup.protocol")}
          value={protocol}
          onChange={pick}
          items={[
            { id: "https", label: "HTTPS" },
            { id: "ssh", label: "SSH" },
          ]}
        />
      )}
      <div className="backup-field__row">
        <input
          id={id}
          className={`padd__input mono${locked ? " is-locked" : ""}`}
          autoComplete="off"
          data-bwignore
          placeholder={t(`backup.placeholder.${protocol}`)}
          readOnly={locked}
          tabIndex={locked ? -1 : undefined}
          value={value}
          onChange={(event) => {
            onChange(event.target.value);
            check.reset();
          }}
        />
        {action}
      </div>
      {!locked && (
        <span className="card__note backup-field__hint">
          {t(`backup.hint.${protocol}`)}
        </span>
      )}
      {!locked && protocol === "ssh" && hasKey === false && (
        <span className="card__note backup-field__hint" role="status">
          {t("backup.noSshKey")}
        </span>
      )}
      {state.kind === "checking" && (
        <span className="backup-field__state" role="status">
          <Spinner label={t("backup.checking")} />
          {t("backup.checking")}
        </span>
      )}
      {state.kind === "ok" && (
        <span
          className="backup-field__state backup-field__state--ok"
          role="status"
        >
          <CheckCircle className="ic" weight="fill" aria-hidden="true" />
          {t("backup.reachable")}
        </span>
      )}
      {state.kind === "error" && (
        <StatusText variant="form-error" role="alert">
          {t(`backup.unreachable.${state.reason}`, {
            defaultValue: t("backup.unreachable.failed"),
          })}
        </StatusText>
      )}
    </div>
  );
}
