import { useCallback, useEffect, useState } from "react";
import {
  getProjectSettings,
  putProjectSettings,
} from "@/services/SettingsService";
import type { ProjectConventions } from "@/globals/ts/types/ResInterfaces";
import { useTranslation } from "react-i18next";
import i18n from "@/libs/lang/i18n";
import EmptyState from "@/components/ui/emptyState/EmptyState";
import {
  ChecksForm,
  GitForm,
} from "@/components/settings/conventionsForm/ConventionsForm";
import SettingsSectionFrame from "@/components/settings/settingsSectionFrame/SettingsSectionFrame";
import { useSectionStatus } from "@/hooks/useSectionStatus";
import Banner from "@/components/ui/banner/Banner";
import Button from "@/components/ui/button/Button";
import { acceptProjectChecksNow } from "@/services/ProjectsService";
import { currentProjectId } from "@/services/RouteService";
import { showErrorToast } from "@/utils/feedback/ToastUtils";
import { errorText } from "@/services/ApiErrorService";

/** The project's git conventions, or its checks (the definition of done per repo). */
export default function ConventionsSection({
  kind,
}: {
  kind: "git" | "checks";
}) {
  const { t } = useTranslation("settings");
  const status = useSectionStatus();
  const { showNote } = status;
  const [conv, setConv] = useState<ProjectConventions | null>(null);
  const [dirty, setDirty] = useState(false);

  /** Read the saved conventions (on opening, and on Cancel, which drops the edits). */
  const reload = useCallback(() => {
    getProjectSettings().then(
      (data) => {
        setConv({
          git: data.git ?? {},
          checks: data.checks ?? [],
          channels: data.channels,
          trusted: data.trusted,
          checks_accepted: data.checks_accepted,
        });
        setDirty(false);
      },
      () => showNote(i18n.t("settings:shared.couldNotLoadProject"), true)
    );
  }, [showNote]);

  useEffect(() => {
    reload();
  }, [reload]);

  function saveConventions() {
    if (!conv) {
      return;
    }
    void status.save(async () => {
      const saved = await putProjectSettings({
        git: conv.git,
        checks: conv.checks.filter((row) => row.cmd.trim()),
      });
      setConv({
        git: saved.git ?? {},
        checks: saved.checks ?? [],
        channels: saved.channels,
        trusted: saved.trusted,
        checks_accepted: saved.checks_accepted,
      });
      setDirty(false);
    }, t("shared.couldNotSave"));
  }

  async function acceptChecks() {
    const projectId = currentProjectId();
    if (!projectId) {
      return;
    }
    try {
      await acceptProjectChecksNow(projectId);
      reload();
    } catch (cause) {
      showErrorToast(errorText(cause, i18n.t("settings:shared.couldNotSave")));
    }
  }

  function edit(next: ProjectConventions) {
    setConv(next);
    setDirty(true);
    status.setSaved(false);
  }

  return (
    <SettingsSectionFrame
      status={status}
      save={{
        onSave: saveConventions,
        onCancel: reload,
        disabled: !dirty,
      }}
    >
      {!conv && (
        <EmptyState tone="loading">
          {t("conventionsSection.loadingSettings")}
        </EmptyState>
      )}
      {kind === "git" && conv && (
        <GitForm value={conv.git} onChange={(git) => edit({ ...conv, git })} />
      )}
      {kind === "checks" && conv && (
        <>
          {conv.trusted && conv.checks_accepted === false && (
            <Banner
              variant="warn"
              action={
                <Button size="sm" onClick={() => void acceptChecks()}>
                  {t("conventionsSection.acceptChecks")}
                </Button>
              }
            >
              {t("conventionsSection.checksChanged")}
            </Banner>
          )}
          <ChecksForm
            value={conv.checks}
            onChange={(checks) => edit({ ...conv, checks })}
          />
        </>
      )}
    </SettingsSectionFrame>
  );
}
