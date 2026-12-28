import { useTranslation } from "react-i18next";
import type { LoginState } from "@/utils/LoginUtils";

interface LoginStatusProps {
  state: LoginState;
  /** When the login stops working (or stopped), if the agent says. */
  expires?: string | null;
  /** The command that signs in. */
  command?: string;
  /** The kind of login: `account`, `api_key`, `providers` or `console`. */
  kind?: string | null;
  /** The plan ("claude.ai · Pro", "ChatGPT") or the provider names. */
  detail?: string | null;
}

/** One line saying whether an agent's login works, what kind it is, and how to renew it. */
export default function LoginStatus({
  state,
  expires,
  command,
  kind,
  detail,
}: LoginStatusProps) {
  const { t, i18n } = useTranslation("common");
  const parsed = expires ? new Date(expires) : null;
  const date =
    parsed && !Number.isNaN(parsed.getTime())
      ? parsed.toLocaleDateString(i18n.language)
      : null;
  const renew = (
    <>
      {" "}
      {command ? (
        <>
          {t("login.signInWith")} <code className="mono">{command}</code>
        </>
      ) : (
        t("login.signInSettings")
      )}
    </>
  );
  // The kind of login, read-only and without the account: the plan, the API key, the providers.
  const kindText =
    kind === "account"
      ? t("login.account", { name: detail ?? "" })
      : kind === "api_key"
        ? t("login.apiKey")
        : kind === "providers"
          ? (detail ?? null)
          : null;
  const withKind = (text: string) =>
    kindText ? `${kindText} · ${text}` : text;

  if (state === "ok") {
    return (
      <span>
        {withKind(date ? t("login.okUntil", { date }) : t("login.okNoExpiry"))}
      </span>
    );
  }
  if (state === "expired") {
    return (
      <span>
        {withKind(date ? t("login.expiredOn", { date }) : t("login.expired"))}
        {renew}
      </span>
    );
  }
  if (state === "signed_out") {
    if (kind === "console") {
      // Stored credentials, but OpenCode's Console login is gone: sign in again, not "not signed in".
      return (
        <span>
          {t("login.reconnectConsole")}
          {renew}
        </span>
      );
    }
    return (
      <span>
        {withKind(t("login.signedOut"))}
        {renew}
      </span>
    );
  }
  return <span>{withKind(t("login.unknown"))}</span>;
}
