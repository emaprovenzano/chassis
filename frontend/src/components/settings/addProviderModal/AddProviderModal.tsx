import "./AddProviderModal.scss";
import { useEffect, useId, useMemo, useState } from "react";
import { listHarnesses } from "@/services/SessionsService";
import type { HarnessInfo } from "@/globals/ts/types/DataInterfaces";
import { useTranslation } from "react-i18next";
import i18n from "@/libs/lang/i18n";
import ProviderModalFrame from "@/components/settings/providerModalFrame/ProviderModalFrame";
import AddProviderAgentPath from "@/components/settings/addProviderAgentPath/AddProviderAgentPath";
import AddProviderApiKeyPath from "@/components/settings/addProviderApiKeyPath/AddProviderApiKeyPath";
import Button from "@/components/ui/button/Button";
import Spinner from "@/components/ui/spinner/Spinner";

interface AddProviderModalProps {
  onCancel: () => void;
  onSaved: () => void;
}

/** One card of step 1: a harness on its own sign-in, or on another server with an API key. */
interface Card {
  key: string;
  harness: HarnessInfo | null;
  /** The harness talks to another server: the API-key path. */
  endpoint: boolean;
  name: string;
  text: string;
  state: string;
  disabled: boolean;
}

/** Why a harness cannot start here: the commands it needs and cannot find. */
function missingState(harness: HarnessInfo): string {
  return harness.installed
    ? ""
    : `${i18n.t("settings:addProviderModal.notInstalled")} — ${i18n.t(
        "settings:addProviderModal.missing",
        {
          list: harness.missing.join(", "),
        }
      )}`;
}

/**
 * Add a connection: one list of the harnesses chassis can run, installed ones first, then the path
 * of the choice — a harness on its own sign-in, or, for a harness that takes another server, a
 * server with an API key — each in its own component with its own state.
 */
export default function AddProviderModal({
  onCancel,
  onSaved,
}: AddProviderModalProps) {
  const { t } = useTranslation("settings");
  const titleId = useId();
  const [harnesses, setHarnesses] = useState<HarnessInfo[] | null>(null);
  const [chosen, setChosen] = useState<Card | null>(null);

  useEffect(() => {
    let active = true;
    listHarnesses().then(
      (rows) => active && setHarnesses(rows),
      () => active && setHarnesses([])
    );
    return () => {
      active = false;
    };
  }, []);

  // The addable cards first, the sign-in cards of what is already configured at the bottom;
  // while the list is read the searching line holds the place, so the modal keeps its size.
  const { available, configured } = useMemo<{
    available: Card[];
    configured: Card[];
  }>(() => {
    const available: Card[] = [];
    const configured: Card[] = [];
    if (harnesses === null) {
      return { available, configured };
    }
    // Unverified harnesses (custom-acp included) are set up in connections.toml (README), not here.
    const listed = harnesses
      .filter((harness) => harness.verified)
      .sort((a, b) => Number(b.installed) - Number(a.installed));
    for (const harness of listed) {
      const own: Card = {
        key: harness.id,
        harness,
        endpoint: false,
        name: harness.label,
        text: t("addProviderModal.useWithTheAccount", {
          label: harness.label,
        }),
        state:
          harness.configured.length > 0
            ? t("addProviderModal.alreadyConfigured")
            : missingState(harness),
        disabled: harness.configured.length > 0 || !harness.installed,
      };
      (harness.configured.length > 0 ? configured : available).push(own);
      if (harness.supports_endpoint) {
        // The API-key path of a configured harness stays addable.
        available.push({
          key: `${harness.id}:endpoint`,
          harness,
          endpoint: true,
          name: `${harness.label} — ${t("addProviderModal.withAnApiKey")}`,
          text: t("addProviderModal.connectAnotherServerThat"),
          state: missingState(harness),
          disabled: !harness.installed,
        });
      }
    }
    return { available, configured };
  }, [harnesses, t]);

  function cardItem(card: Card) {
    return (
      <li key={card.key}>
        <button
          type="button"
          className="ptype__card"
          disabled={card.disabled}
          onClick={() => setChosen(card)}
        >
          <span className="ptype__name">{card.name}</span>
          <span className="ptype__text">{card.text}</span>
          <span className="ptype__state">{card.state}</span>
        </button>
      </li>
    );
  }

  if (chosen?.harness && chosen.endpoint) {
    return (
      <AddProviderApiKeyPath
        harness={chosen.harness}
        onCancel={onCancel}
        onSaved={onSaved}
        onBack={() => setChosen(null)}
      />
    );
  }
  if (chosen?.harness) {
    return (
      <AddProviderAgentPath
        row={chosen.harness}
        onCancel={onCancel}
        onSaved={onSaved}
        onBack={() => setChosen(null)}
      />
    );
  }

  return (
    <ProviderModalFrame
      title={t("shared.addConnection")}
      titleId={titleId}
      onClose={onCancel}
      compact
      step={{ n: 1, total: 2 }}
      footer={<Button onClick={onCancel}>{t("common:general.cancel")}</Button>}
    >
      <p className="ptype__intro">{t("addProviderModal.chooseAHarnessFor")}</p>
      <ul
        className="ptype"
        aria-label={t("shared.harness")}
        aria-busy={harnesses === null}
      >
        {harnesses === null ? (
          <li className="ptype__searching" role="status">
            <Spinner label={t("addProviderModal.searching")} />
            {t("addProviderModal.searching")}
          </li>
        ) : (
          <>
            {available.map(cardItem)}
            {available.length > 0 && configured.length > 0 && (
              <li
                className="ptype__divider"
                role="separator"
                aria-hidden="true"
              />
            )}
            {configured.map(cardItem)}
          </>
        )}
      </ul>
    </ProviderModalFrame>
  );
}
