import { useCallback, useEffect, useState } from "react";
import { Browser, Desktop } from "@phosphor-icons/react";
import { useTranslation } from "react-i18next";
import Badge from "@/components/ui/badge/Badge";
import Button from "@/components/ui/button/Button";
import ConfirmDialog from "@/components/ui/confirmDialog/ConfirmDialog";
import ListRow from "@/components/ui/listRow/ListRow";
import StatusText from "@/components/ui/statusText/StatusText";
import type { LoginInfo } from "@/globals/ts/types/ResInterfaces";
import { statusOf } from "@/services/ApiErrorService";
import { fetchLogins, revokeLogin } from "@/services/LoginsService";
import { relativeTime } from "@/utils/RelativeTimeUtils";
import "./LoginsList.scss";

interface LoginsListProps {
  /** Changes when the section ended other sessions: the list reads again. */
  reloadKey?: number;
  /** The number of sessions that are not this one, for the section's button. */
  onCount?: (others: number) => void;
}

/** The signed-in windows and browsers, one row each, with the action that ends it. */
export default function LoginsList({
  reloadKey = 0,
  onCount,
}: LoginsListProps) {
  const { t } = useTranslation("settings");
  const [sessions, setSessions] = useState<LoginInfo[] | null>(null);
  const [failed, setFailed] = useState(false);
  const [confirmId, setConfirmId] = useState<string | null>(null);

  const load = useCallback(() => {
    fetchLogins().then(
      (reply) => {
        setSessions(reply.sessions);
        setFailed(false);
      },
      () => setFailed(true)
    );
  }, []);

  useEffect(load, [load, reloadKey]);

  const others = (sessions ?? []).filter((session) => !session.current).length;
  useEffect(() => {
    onCount?.(others);
  }, [others, onCount]);

  async function end(id: string) {
    setConfirmId(null);
    try {
      await revokeLogin(id);
      load();
    } catch (cause) {
      if (statusOf(cause) === 404) {
        load(); // already gone: nothing to report
        return;
      }
      setFailed(true);
    }
  }

  if (failed) {
    return (
      <StatusText variant="form-error" role="alert">
        {t("serverSection.loginsError")}
      </StatusText>
    );
  }
  if (sessions === null) {
    return null;
  }
  const confirming = sessions.find((session) => session.id === confirmId);
  return (
    <>
      {sessions.map((session) => (
        <ListRow key={session.id} className="logins__row">
          <span className="logins__icon">
            {session.kind === "app" ? (
              <Desktop className="ic" aria-hidden="true" />
            ) : (
              <Browser className="ic" aria-hidden="true" />
            )}
          </span>
          <span className="logins__text">
            <span className="l1">
              <span className="t">
                {session.label || t("serverSection.unknownDevice")}
              </span>
              {session.current && (
                <Badge variant="accent">{t("serverSection.thisWindow")}</Badge>
              )}
            </span>
            <span className="logins__meta">
              {t("serverSection.lastUsed", {
                when: relativeTime(session.last_seen),
              })}
            </span>
          </span>
          <Button
            size="sm"
            variant="ghost"
            className="logins__end"
            onClick={() =>
              session.current ? setConfirmId(session.id) : void end(session.id)
            }
          >
            {t("serverSection.revoke")}
          </Button>
        </ListRow>
      ))}
      {confirming && (
        <ConfirmDialog
          title={t("serverSection.revokeCurrentConfirm")}
          confirmLabel={t("serverSection.revoke")}
          onConfirm={() => void end(confirming.id)}
          onCancel={() => setConfirmId(null)}
        />
      )}
    </>
  );
}
