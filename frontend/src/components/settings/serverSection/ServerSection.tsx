import { useEffect, useState } from "react";
import { useStopServer } from "@/hooks/useStopServer";
import pkg from "../../../../package.json";
import { useTranslation } from "react-i18next";
import Card from "@/components/ui/card/Card";
import InfoRows, { type InfoRow } from "@/components/ui/infoRows/InfoRows";
import { fetchWorkingSessions } from "@/services/ServerService";
import Button from "@/components/ui/button/Button";
import SettingsSectionFrame from "@/components/settings/settingsSectionFrame/SettingsSectionFrame";
import { StopChassisDialog } from "@/components/project/stopChassis/StopChassis";
import StatusText from "@/components/ui/statusText/StatusText";
import ConfirmDialog from "@/components/ui/confirmDialog/ConfirmDialog";
import LoginsList from "@/components/settings/loginsList/LoginsList";
import { revokeOtherLogins } from "@/services/LoginsService";

type WorkingNow = Awaited<ReturnType<typeof fetchWorkingSessions>>;

/** The version, the signed-in windows and browsers, and the button that stops the server. */
export default function ServerSection() {
  const { t } = useTranslation("settings");
  const { confirm, stopState, ask, stop, cancel } = useStopServer();
  const [working, setWorking] = useState<WorkingNow | null>(null);
  const [others, setOthers] = useState(0);
  const [reloadKey, setReloadKey] = useState(0);
  const [askingOthers, setAskingOthers] = useState(false);
  const [revokeFailed, setRevokeFailed] = useState(false);

  useEffect(() => {
    let active = true;
    fetchWorkingSessions().then(
      (found) => active && setWorking(found),
      () => undefined
    );
    return () => {
      active = false;
    };
  }, []);

  async function endOthers() {
    setAskingOthers(false);
    try {
      await revokeOtherLogins();
      setRevokeFailed(false);
      setReloadKey((key) => key + 1);
    } catch {
      setRevokeFailed(true);
    }
  }

  const busy = working?.sessions.length ?? 0;
  const sessions =
    working === null
      ? "…"
      : busy === 0
        ? t("serverSection.noneWorking")
        : t("serverSection.working", { count: busy });
  const rows: InfoRow[] = [
    {
      label: t("serverSection.version"),
      value: `chassis v${pkg.version}`,
      mono: true,
    },
    {
      label: t("serverSection.address"),
      value: window.location.origin,
      mono: true,
    },
    ...(working?.state_dir
      ? [
          {
            label: t("serverSection.dataAndLogs"),
            value: working.state_dir,
            mono: true,
          },
        ]
      : []),
    { label: t("serverSection.sessions"), value: sessions },
  ];

  return (
    <SettingsSectionFrame>
      <Card flush title={t("serverSection.server")}>
        <InfoRows rows={rows} />
      </Card>
      <Card
        title={t("serverSection.logins")}
        hint={t("serverSection.loginsHint")}
        action={
          <Button
            size="sm"
            variant="secondary"
            disabled={others === 0}
            onClick={() => setAskingOthers(true)}
          >
            {t("serverSection.revokeOthers")}
          </Button>
        }
      >
        <LoginsList reloadKey={reloadKey} onCount={setOthers} />
        {revokeFailed && (
          <StatusText variant="form-error" role="alert">
            {t("serverSection.loginsError")}
          </StatusText>
        )}
      </Card>
      {askingOthers && (
        <ConfirmDialog
          title={t("serverSection.revokeOthersConfirm", { count: others })}
          confirmLabel={t("serverSection.revokeOthersAction")}
          onConfirm={() => void endOthers()}
          onCancel={() => setAskingOthers(false)}
        />
      )}
      <Card
        tone="danger"
        title={t("serverSection.stopTheServer")}
        hint={t("serverSection.runningAgentsStopWith")}
        action={
          <Button
            variant="danger"
            disabled={stopState === "stopped"}
            onClick={() => void ask()}
          >
            {t("serverSection.stopServer")}
          </Button>
        }
      />
      {stopState === "stopped" && (
        <StatusText variant="form-ok" as="span">
          {t("serverSection.serverStoppedCloseThis")}
        </StatusText>
      )}
      {stopState === "error" && (
        <StatusText variant="form-error" as="span" role="alert">
          {t("serverSection.couldNotStopThe")}
        </StatusText>
      )}
      {confirm && (
        <StopChassisDialog
          sessions={confirm}
          onCancel={cancel}
          onConfirm={() => void stop()}
        />
      )}
    </SettingsSectionFrame>
  );
}
