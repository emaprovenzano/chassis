import "./RunView.scss";
import type { RunSummary } from "@/globals/ts/types/ResInterfaces";
import ProviderBadge from "@/components/sessions/providerBadge/ProviderBadge";
import StatusPill from "@/components/sessions/statusPill/StatusPill";
import {
  displayStatus,
  formatClock,
  formatClockTime,
  formatUsd,
  repoLabel,
  runTitle,
} from "@/services/RunsService";
import { externalLabel, isExternal } from "@/services/RunsExternalService";
import { useModelName } from "@/hooks/useModelName";
import { useContinueExternal } from "@/hooks/useContinueExternal";
import EventStream from "@/components/runs/eventStream/EventStream";
import { useTranslation } from "react-i18next";
import Button from "@/components/ui/button/Button";

interface RunViewProps {
  run: RunSummary;
  runs: RunSummary[];
  onOpenRun: (runId: string) => void;
  /** A chassis session was created by continuing an external run. */
  onContinued?: (run: RunSummary) => void;
}

export default function RunView({
  run,
  runs,
  onOpenRun,
  onContinued,
}: RunViewProps) {
  const { t } = useTranslation("common");
  const external = isExternal(run);
  const modelNamed = useModelName();
  const continuing = useContinueExternal({
    onResumed: (created) =>
      onContinued ? onContinued(created) : onOpenRun(created.run_id),
  });
  const cost = formatUsd(run.cost_usd);
  const repo = repoLabel(run);
  const started = formatClockTime(run.started_at);
  const parentRun = run.parent
    ? (runs.find(
        (candidate) =>
          candidate.run_id === run.parent || candidate.task === run.parent
      ) ?? null)
    : null;

  return (
    <section
      className="run-view"
      aria-label={t("runs:runView.run", { task: run.task })}
    >
      <header className="run-h">
        <div className="run-h__title">
          <h1>{external ? runTitle(run) : run.task}</h1>
          {external ? (
            <span
              className="prov ext"
              title={t("general.openedOutsideChassis")}
            >
              {externalLabel(run)}
            </span>
          ) : (
            <ProviderBadge
              connection={run.connection}
              harness={run.harness}
              model={run.model}
            />
          )}
          <StatusPill
            status={displayStatus(run)}
            awaiting={run.awaiting_reply === true}
          />
          <span className="spacer" />
          {run.parent && (
            <span className="run-parent">
              {t("runs:runView.spawnedBy")}{" "}
              {parentRun ? (
                <Button
                  variant="link"
                  onClick={() => onOpenRun(parentRun.run_id)}
                >
                  {run.parent}
                </Button>
              ) : (
                run.parent
              )}
            </span>
          )}
        </div>
        <div className="kv">
          <div>
            <small>{t("general.model")}</small>
            <span title={run.model}>
              {run.model ? modelNamed(run.connection, run.model) : "—"}
            </span>
          </div>
          <div>
            <small>Repo@branch</small>
            <span title={repo ?? undefined}>{repo ?? "—"}</span>
          </div>
          <div>
            <small>cwd</small>
            <span title={run.cwd}>{run.cwd}</span>
          </div>
          <div>
            <small>{t("runs:runView.startedElapsed")}</small>
            <span>
              {started ? `${started} · ` : ""}
              {formatClock(run.elapsed_s)}
            </span>
          </div>
          <div>
            <small>{t("runs:runView.estCost")}</small>
            <span>{cost ?? "—"}</span>
          </div>
          <div>
            <small>{t("runs:runView.turns")}</small>
            <span>{run.num_turns ?? "—"}</span>
          </div>
        </div>
      </header>
      {external && (
        <div className="ext-banner" role="status">
          <span>{t("general.openedOutsideChassis")}</span>
          {continuing.progress && <span>{continuing.progress}</span>}
          <span className="spacer" />
          {run.resumed_as ? (
            <Button
              variant="primary"
              onClick={() => onOpenRun(run.resumed_as as string)}
            >
              {t("runs:runView.openChassisSession")}
            </Button>
          ) : (
            <Button
              variant="primary"
              disabled={continuing.busy}
              onClick={() => continuing.start(run)}
            >
              {t("runs:runView.continueHere")}
            </Button>
          )}
        </div>
      )}
      <div className="run-body">
        <EventStream
          runId={run.run_id}
          summary={run}
          runs={runs}
          onOpenRun={onOpenRun}
        />
      </div>
      {continuing.dialog}
    </section>
  );
}
