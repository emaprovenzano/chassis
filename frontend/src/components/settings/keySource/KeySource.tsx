import "./KeySource.scss";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { isVariableName, looksLikeKey } from "@/utils/ProviderKeyUtils";
import { connectionMessage } from "@/utils/ProviderMessagesUtils";
import Button from "@/components/ui/button/Button";
import StatusText from "@/components/ui/statusText/StatusText";
import Hint from "@/components/ui/hint/Hint";
import InfoTip from "@/components/ui/infoTip/InfoTip";

interface KeySourceProps {
  /** The pasted key: the only thing the user types for the key. */
  keyValue: string;
  onKey: (value: string) => void;
  /** The variable of the user's shell: the name, never the value. */
  variable: string;
  onVariable: (value: string) => void;
  /** The preset's well-known variable, when it exists on this machine. */
  envFound?: string | null;
  /** The keyring: `kind` is the reason when it cannot be used (`module_missing`, …). */
  keyringAvailable: boolean;
  keyringKind: string | null;
  keyringReason: string | null;
}

/**
 * The "Chiave" field: one password field, and below it the way out for the users
 * who keep keys in their shell — "Oppure usa una variabile d'ambiente" opens one field with the
 * variable's name. chassis keeps no key: a pasted key goes to the OS keyring, a variable is read by
 * Claude Code itself from the user's login shell.
 */
export default function KeySource({
  keyValue,
  onKey,
  variable,
  onVariable,
  envFound = null,
  keyringAvailable,
  keyringKind,
  keyringReason,
}: KeySourceProps) {
  const { t } = useTranslation("settings");
  // The field is opened by the link, and it is always shown while it holds a name: a preset chosen
  // after the mount prefills it, and a name the user cannot see must never be saved.
  const [opened, setOpened] = useState(Boolean(envFound));
  const open = opened || variable.trim().length > 0;
  const variableInvalid =
    variable.trim().length > 0 && !isVariableName(variable);
  const variableIsKey = looksLikeKey(variable);
  return (
    <div className="keysrc">
      {!open && (
        <div className="keysrc__row">
          <input
            type="password"
            className="padd__input"
            aria-label={t("shared.apiKey")}
            autoComplete="off"
            data-bwignore
            spellCheck={false}
            placeholder={t("keySource.pasteTheKeyHere")}
            value={keyValue}
            onChange={(event) => onKey(event.target.value)}
          />
          <InfoTip label={t("keySource.aboutTheKey")}>
            {t("keySource.theKeyIsStored")}
          </InfoTip>
        </div>
      )}
      {!keyringAvailable && (
        <Hint className="keysrc__note" role="status">
          {connectionMessage(keyringKind) ?? t("keySource.theKeyringCannotBe")}
          {keyringKind === "module_missing" && keyringReason
            ? ` (${keyringReason})`
            : ""}
        </Hint>
      )}
      <Hint className="keysrc__alt">
        <Button
          variant="link"
          aria-expanded={open}
          onClick={() => {
            if (open) {
              onVariable("");
            } else {
              onKey("");
              onVariable(envFound ?? "");
            }
            setOpened(!open);
          }}
        >
          {open
            ? t("keySource.pasteAKeyInstead")
            : t("keySource.orUseAnEnvironment")}
        </Button>
      </Hint>
      {open && (
        <>
          <div className="keysrc__row">
            <input
              className="padd__input mono"
              aria-label={t("keySource.variableName")}
              autoComplete="off"
              data-bwignore
              spellCheck={false}
              placeholder="DEEPSEEK_API_KEY"
              value={variable}
              onChange={(event) => onVariable(event.target.value)}
            />
            <InfoTip label={t("keySource.aboutTheVariable")}>
              {t("keySource.chassisStoresOnlyThe")}
            </InfoTip>
          </div>
          <Hint>{t("keySource.chassisDoesNotRead")}</Hint>
          {variableIsKey ? (
            <StatusText variant="form-error" role="alert">
              {t("keySource.thisLooksLikeA")}
            </StatusText>
          ) : (
            variableInvalid && (
              <StatusText variant="form-error" role="alert">
                {t("keySource.aVariableNameIs")}
              </StatusText>
            )
          )}
        </>
      )}
    </div>
  );
}
