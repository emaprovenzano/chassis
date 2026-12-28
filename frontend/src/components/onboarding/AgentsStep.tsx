import { useEffect, useState } from "react";
import { CheckCircle } from "@phosphor-icons/react";
import { useTranslation } from "react-i18next";
import type { HarnessInfo } from "@/globals/ts/types/DataInterfaces";
import type { ConnectionInfo } from "@/globals/ts/types/ResInterfaces";
import {
  checkConnection,
  listHarnesses,
  removeConnection,
  saveConnection,
} from "@/services/SessionsService";
import AddProviderModal from "@/components/settings/addProviderModal/AddProviderModal";
import Button from "@/components/ui/button/Button";
import StepShell from "./StepShell";
import Spinner from "@/components/ui/spinner/Spinner";
import LoginStatus from "@/components/ui/loginStatus/LoginStatus";
import { loginBlocked, loginStateOf } from "@/utils/LoginUtils";

const INSTALL_DOCS =
  "https://github.com/emaprovenzano/chassis/blob/main/README.md#install";

/** How far linking an agent has got when "Next" is pressed. */
type Link = { state: "busy" | "done" } | { state: "error"; message: string };

/** How long the green checks stay in view before the step moves on by itself. */
const DONE_PAUSE_MS = 600;

/**
 * Step 2: the agents chassis found, each with a checkbox, none checked: the user only says which
 * ones to use. Nothing is linked while boxes are ticked. On Next each checked agent gets its
 * connection and its models (the same check and save as "Connect it here" in Settings), each
 * unchecked one loses its connection (the built-in Claude Pro included), with a spinner, a check
 * or an error on the row; when all are done the step moves on by itself.
 */
export default function AgentsStep({
  connections,
  onRefresh,
  picked,
  onPicked,
  onBack,
  onNext,
}: {
  connections: ConnectionInfo[];
  onRefresh: () => void;
  /** The ids of the harnesses the user checked. */
  picked: string[];
  onPicked: (next: string[]) => void;
  onBack: () => void;
  onNext: () => void;
}) {
  const { t } = useTranslation("onboarding");
  const [harnesses, setHarnesses] = useState<HarnessInfo[] | null>(null);
  const [connecting, setConnecting] = useState(false);
  const [busy, setBusy] = useState(false);
  const [links, setLinks] = useState<Record<string, Link>>({});
  const [error, setError] = useState<string | null>(null);

  const [tick, setTick] = useState(0);
  useEffect(() => {
    let active = true;
    listHarnesses().then(
      (rows) => active && setHarnesses(rows.filter((row) => row.verified)),
      () => active && setHarnesses([])
    );
    return () => {
      active = false;
    };
  }, [tick]);

  /** Read the connections and the harnesses again (after signing in from a terminal). */
  function recheck() {
    onRefresh();
    setHarnesses(null);
    setTick((value) => value + 1);
  }
  const checking = harnesses === null;

  const ownOf = (harnessId: string) =>
    connections.filter((item) => item.harness === harnessId && item.available);
  /** A connection on another server (an API key) does not need the agent's own login. */
  const ownKeyed = (harnessId: string) =>
    ownOf(harnessId).some((item) => Boolean(item.endpoint));
  /** An agent can be checked when chassis can run it through a connection of its own, or when it
   *  is signed in on its own; a connection with its own server outlives a subscription login. */
  const usable = (row: HarnessInfo) =>
    row.installed &&
    (ownKeyed(row.id) ||
      (!loginBlocked(loginStateOf(row)) &&
        (ownOf(row.id).length > 0 || loginStateOf(row) === "ok")));
  const anyUsable = (harnesses ?? []).some(usable);

  function setLink(id: string, link: Link) {
    setLinks((current) => ({ ...current, [id]: link }));
  }

  /** Link one checked agent (one without a connection gets made and its models read), or drop one
   *  that was unchecked. Returns whether it worked; an error stays on its row. */
  async function settle(row: HarnessInfo): Promise<boolean> {
    const wanted = picked.includes(row.id);
    if (!wanted && row.configured.length === 0) {
      return true;
    }
    setLink(row.id, { state: "busy" });
    try {
      if (!wanted) {
        await Promise.all(row.configured.map((id) => removeConnection(id)));
      } else if (ownOf(row.id).length === 0) {
        const found = await checkConnection(row.id);
        if (!found.ok) {
          throw new Error(found.error ?? t("agents.couldNotConnect"));
        }
        await saveConnection({
          id: row.id,
          harness: row.id,
          label: row.label,
          models: found.models,
        });
      }
      setLink(row.id, { state: "done" });
      return true;
    } catch (cause) {
      const message =
        cause instanceof Error && cause.message
          ? cause.message
          : t("agents.couldNotConnect");
      setLink(row.id, { state: "error", message });
      return false;
    }
  }

  async function next() {
    setBusy(true);
    setError(null);
    const results = await Promise.all((harnesses ?? []).map(settle));
    onRefresh();
    if (results.every(Boolean)) {
      await new Promise((resolve) => setTimeout(resolve, DONE_PAUSE_MS));
      onNext();
      return;
    }
    setBusy(false);
    recheck();
  }

  return (
    <StepShell
      error={error}
      left={<Button onClick={onBack}>{t("back")}</Button>}
      right={
        <Button
          variant="primary"
          disabled={checking || busy || (anyUsable && picked.length === 0)}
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
        <h2 className="onb-head__title">{t("agents.title")}</h2>
        <p className="onb-head__text">{t("agents.intro")}</p>
      </div>
      <ul className="onb-list" aria-busy={harnesses === null}>
        {harnesses === null && (
          <li className="onb-list__row">
            <Spinner label={t("agents.checking")} />
            <span className="onb-list__sub">{t("agents.checking")}</span>
          </li>
        )}
        {harnesses?.map((harness) => {
          const own = ownOf(harness.id);
          const isUsable = usable(harness);
          const login = loginStateOf(harness);
          // A login that is gone blocks the harness only when no connection has a server of its own.
          const blocked =
            harness.installed && loginBlocked(login) && !ownKeyed(harness.id);
          return (
            <li className="onb-list__row" key={harness.id}>
              <label className="onb-list__name">
                <input
                  type="checkbox"
                  className="onb-check"
                  checked={picked.includes(harness.id)}
                  disabled={!isUsable || busy}
                  onChange={(event) =>
                    onPicked(
                      event.target.checked
                        ? [...picked, harness.id]
                        : picked.filter((id) => id !== harness.id)
                    )
                  }
                />{" "}
                {harness.label}
              </label>
              {links[harness.id]?.state === "busy" ? (
                <span className="onb-state">
                  <Spinner label={t("agents.linking")} />
                  {t("agents.linking")}
                </span>
              ) : links[harness.id]?.state === "done" ? (
                <span className="onb-state is-ok">
                  <CheckCircle
                    className="ic"
                    weight="fill"
                    aria-hidden="true"
                  />
                  {t("agents.linked")}
                </span>
              ) : blocked ? (
                <span className="onb-state is-warn">
                  {login === "expired"
                    ? t("agents.loginExpired")
                    : t("agents.loginSignedOut")}
                </span>
              ) : isUsable ? (
                <span className="onb-state is-ok">
                  <CheckCircle
                    className="ic"
                    weight="fill"
                    aria-hidden="true"
                  />
                  {t("agents.ready")}
                </span>
              ) : harness.installed ? (
                <span className="onb-state is-warn">
                  {t("agents.toConnect")}
                </span>
              ) : (
                <span className="onb-state is-muted">
                  {t("agents.notInstalled")}
                </span>
              )}
              <span className="onb-list__sub">
                {blocked ? (
                  <>
                    <LoginStatus
                      state={login}
                      expires={harness.login_expires}
                      command={harness.login_hint}
                      kind={harness.login_kind}
                      detail={harness.login_detail}
                    />{" "}
                    <Button
                      variant="link"
                      onClick={recheck}
                      disabled={checking}
                    >
                      {t("agents.recheck")}
                    </Button>
                  </>
                ) : own.length > 0 ? (
                  <>
                    {t("agents.installedConnected", {
                      names: own.map((item) => item.label).join(", "),
                    })}
                    {login === "unknown" && (
                      <>
                        {" · "}
                        <LoginStatus state={login} />
                      </>
                    )}
                  </>
                ) : isUsable ? (
                  t("agents.signedIn")
                ) : harness.installed ? (
                  <>
                    {harness.login_hint
                      ? t("agents.signInWith")
                      : t("agents.signInSettings")}{" "}
                    {harness.login_hint && (
                      <code className="mono">{harness.login_hint}</code>
                    )}
                    {harness.login_hint ? ", " : " "}
                    <Button
                      variant="link"
                      onClick={recheck}
                      disabled={checking}
                    >
                      {t("agents.recheck")}
                    </Button>{" "}
                    ·{" "}
                    <Button variant="link" onClick={() => setConnecting(true)}>
                      {t("agents.connect")}
                    </Button>
                  </>
                ) : (
                  <>
                    {t("agents.missing", { list: harness.missing.join(", ") })}{" "}
                    {harness.docs && (
                      <a
                        href={harness.docs}
                        target="_blank"
                        rel="noreferrer noopener"
                      >
                        {t("agents.howToInstall")}
                      </a>
                    )}
                  </>
                )}
              </span>
              {links[harness.id]?.state === "error" && (
                <span className="onb-list__error" role="alert">
                  {(links[harness.id] as { message: string }).message}
                </span>
              )}
            </li>
          );
        })}
      </ul>
      {anyUsable && picked.length === 0 && (
        <p className="onb-note">{t("agents.pickOne")}</p>
      )}
      <p className="onb-note">
        {t("agents.footnote")}{" "}
        <a href={INSTALL_DOCS} target="_blank" rel="noreferrer noopener">
          {t("agents.howToInstallAll")}
        </a>
      </p>
      {connecting && (
        <AddProviderModal
          onCancel={() => setConnecting(false)}
          onSaved={() => {
            setConnecting(false);
            recheck();
          }}
        />
      )}
    </StepShell>
  );
}
