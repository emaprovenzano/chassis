import { useEffect, useState } from "react";
import {
  getProjectSettings,
  putProjectSettings,
} from "@/services/SettingsService";
import { useTranslation } from "react-i18next";
import i18n from "@/libs/lang/i18n";
import Card from "@/components/ui/card/Card";
import Stepper from "@/components/ui/stepper/Stepper";
import SettingsSectionFrame from "@/components/settings/settingsSectionFrame/SettingsSectionFrame";
import { useSectionStatus } from "@/hooks/useSectionStatus";

const DEFAULT_LOOP_LIMIT = 20;

/** The agent loop limit: messages between agents before a channel pauses and asks you. */
export default function AgentsSection() {
  const { t } = useTranslation("settings");
  const status = useSectionStatus();
  const { showNote } = status;
  const [loopLimit, setLoopLimit] = useState(DEFAULT_LOOP_LIMIT);
  const [loopDraft, setLoopDraft] = useState<number | null>(null);

  useEffect(() => {
    let active = true;
    getProjectSettings().then(
      (data) =>
        active && setLoopLimit(data.channels?.loop_limit ?? DEFAULT_LOOP_LIMIT),
      () =>
        active && showNote(i18n.t("settings:shared.couldNotLoadProject"), true)
    );
    return () => {
      active = false;
    };
  }, [showNote]);

  /** The loop limit is a machine setting (config.toml); the endpoint writes it there. */
  function saveLoopLimit() {
    void status.save(async () => {
      const saved = await putProjectSettings({
        channels: { loop_limit: loopDraft ?? loopLimit },
      });
      setLoopLimit(saved.channels?.loop_limit ?? DEFAULT_LOOP_LIMIT);
      setLoopDraft(null);
    }, t("shared.couldNotSave"));
  }

  return (
    <SettingsSectionFrame
      status={status}
      save={{
        onSave: saveLoopLimit,
        onCancel: () => setLoopDraft(null),
        disabled: loopDraft === null || loopDraft === loopLimit,
      }}
    >
      <Card
        title={t("common:general.messagesWithoutAUser")}
        hint={t("agentsSection.afterThisManyMessages")}
        action={
          <Stepper
            label={t("agentsSection.loopLimit")}
            value={loopDraft ?? loopLimit}
            min={1}
            max={1000}
            decreaseLabel={t("agentsSection.fewer")}
            increaseLabel={t("agentsSection.more")}
            onChange={setLoopDraft}
          />
        }
      />
      <p className="card__note">
        {t("agentsSection.defaultIs", { count: DEFAULT_LOOP_LIMIT })}
      </p>
    </SettingsSectionFrame>
  );
}
