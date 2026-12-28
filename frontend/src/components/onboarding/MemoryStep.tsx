import { useState } from "react";
import { useTranslation } from "react-i18next";
import type { RestoreResult } from "@/globals/ts/types/ResInterfaces";
import type { ProgressResultState } from "@/globals/ts/types/DataInterfaces";
import { putAppSettings } from "@/services/ProjectsService";
import BackupRepoField from "@/components/memory/backupRepoField/BackupRepoField";
import { useBackupCheck } from "@/hooks/useBackupCheck";
import RestoreMemory from "@/components/memory/restoreMemory/RestoreMemory";
import Button from "@/components/ui/button/Button";
import ProgressResult from "@/components/ui/progressResult/ProgressResult";
import Tabs from "@/components/ui/tabs/Tabs";
import InfoRows from "@/components/ui/infoRows/InfoRows";
import StepShell from "./StepShell";

/** What the step shows while the user memory is being created: nothing else is clickable. */
interface Phase {
  state: ProgressResultState;
  detail?: string;
}

/**
 * Step 1: the two memories in a few words, and "do you already have one?". No: an optional backup
 * repository, saved as `memory.backup`; saving creates the user memory. Yes: the restore of
 * Settings (repository or file), then on. Once the answer is confirmed the step shows only the
 * progress of that action — spinner, check with "Next", or X with "Try again" — until it is over.
 */
export default function MemoryStep({
  backup,
  onBackup,
  onNext,
  onRestored,
}: {
  backup: string;
  onBackup: (url: string) => void;
  onNext: () => void;
  onRestored: (result: RestoreResult) => void;
}) {
  const { t } = useTranslation("onboarding");
  const [has, setHas] = useState<"no" | "yes">("no");
  const [phase, setPhase] = useState<Phase | null>(null);
  // The restore form owns its own progress view: this only hides the question until it is over.
  const [restoring, setRestoring] = useState(false);
  const check = useBackupCheck();

  function answer(next: "no" | "yes") {
    setPhase(null);
    setRestoring(false);
    setHas(next);
  }

  async function next() {
    const url = backup.trim();
    setPhase({ state: "running" });
    try {
      const checked = await check.run(url);
      if (!checked.ok) {
        setPhase({
          state: "error",
          detail: t(`memory:backup.unreachable.${checked.reason ?? "failed"}`, {
            defaultValue: t("memory:backup.unreachable.failed"),
          }),
        });
        return;
      }
      await putAppSettings({ memory: { backup: url } });
      setPhase({ state: "ok" });
    } catch (cause) {
      setPhase({
        state: "error",
        detail:
          cause instanceof Error ? cause.message : t("memory.couldNotSave"),
      });
    }
  }

  const question = (
    <div className="onb-field">
      <span className="onb-field__label">{t("memory.question")}</span>
      <Tabs
        variant="segmented"
        className="onb-segmented"
        label={t("memory.question")}
        value={has}
        onChange={answer}
        items={[
          { id: "no", label: t("memory.no") },
          { id: "yes", label: t("memory.yes") },
        ]}
      />
    </div>
  );

  if (has === "yes") {
    return (
      <>
        <div className="modal__body onb-body onb-body--tight">
          <div className="onb-head">
            <h2 className="onb-head__title">{t("memory.title")}</h2>
          </div>
          {!restoring && question}
        </div>
        <RestoreMemory
          onRestored={onRestored}
          onCancel={() => answer("no")}
          cancelLabel={t("back")}
          restoreLabel={t("memory.restoreAndContinue")}
          continueLabel={t("next")}
          onContinue={onNext}
          progressView
          onProgress={setRestoring}
        />
      </>
    );
  }

  if (phase) {
    return (
      <div className="modal__body onb-body">
        <div className="onb-head">
          <h2 className="onb-head__title">{t("memory.title")}</h2>
        </div>
        <ProgressResult
          state={phase.state}
          message={
            phase.state === "running"
              ? t("memory.creating")
              : phase.state === "ok"
                ? t("memory.created")
                : t("common:general.somethingWentWrong")
          }
          detail={phase.state === "error" ? phase.detail : null}
          action={
            phase.state === "ok"
              ? { label: t("next"), onClick: onNext }
              : phase.state === "error"
                ? {
                    label: t("common:general.retry"),
                    onClick: () => setPhase(null),
                  }
                : undefined
          }
        />
      </div>
    );
  }

  return (
    <StepShell
      right={
        <Button variant="primary" onClick={() => void next()}>
          {t("next")}
        </Button>
      }
    >
      <div className="onb-head">
        <h2 className="onb-head__title">{t("memory.title")}</h2>
        <p className="onb-head__text">{t("memory.intro")}</p>
      </div>
      {question}
      <InfoRows
        rows={[
          {
            label: t("memory.userMemory"),
            value: <>{t("memory.userMemoryText")}</>,
          },
          {
            label: t("memory.projectMemory"),
            value: <>{t("memory.projectMemoryText")}</>,
          },
        ]}
      />
      <p className="onb-note">{t("memory.claudeOff")}</p>
      <div className="onb-field">
        <label className="onb-field__label" htmlFor="onb-backup-repo">
          {t("memory.backup")}{" "}
          <span className="onb-field__optional">· {t("optional")}</span>
        </label>
        <BackupRepoField
          id="onb-backup-repo"
          value={backup}
          onChange={onBackup}
          check={check}
        />
        <span className="onb-field__hint">{t("memory.backupHint")}</span>
      </div>
    </StepShell>
  );
}
