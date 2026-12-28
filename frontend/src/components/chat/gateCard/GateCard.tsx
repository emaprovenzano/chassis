import "./GateCard.scss";
import { useState } from "react";
import { ListChecks } from "@phosphor-icons/react";
import type { GateResult } from "@/globals/ts/types/DataInterfaces";
import { fetchGateOutput } from "@/services/ChannelsService";
import { useTranslation } from "react-i18next";
import i18n from "@/libs/lang/i18n";
import TimelineCard, {
  type CardResult,
} from "@/components/ui/timelineCard/TimelineCard";
import Button from "@/components/ui/button/Button";

interface GateCardProps {
  gate: GateResult;
}

/** Milliseconds as a short duration: 850ms, 12.3s, 4m 05s. */
function formatMs(ms: number): string {
  if (!Number.isFinite(ms) || ms < 0) {
    return "";
  }
  if (ms < 1000) {
    return `${Math.round(ms)}ms`;
  }
  const seconds = ms / 1000;
  if (seconds < 60) {
    return `${seconds.toFixed(1)}s`;
  }
  const minutes = Math.floor(seconds / 60);
  return `${minutes}m ${String(Math.round(seconds % 60)).padStart(2, "0")}s`;
}

function commandState(command: GateResult["commands"][number]): {
  label: string;
  className: string;
} {
  if (command.skipped) {
    return { label: i18n.t("chat:gateCard.skipped"), className: "skip" };
  }
  if (command.timed_out) {
    return { label: i18n.t("chat:gateCard.timeout"), className: "fail" };
  }
  if (command.exit_code === 0) {
    return { label: i18n.t("chat:gateCard.passed"), className: "pass" };
  }
  return { label: i18n.t("common:general.failed"), className: "fail" };
}

/** A checkpoint result: pass/fail per command, the last line, and the output on demand. */
export default function GateCard({ gate }: GateCardProps) {
  const { t } = useTranslation("chat");
  const [open, setOpen] = useState<string | null>(null);
  const [outputs, setOutputs] = useState<Record<string, string>>({});
  const [error, setError] = useState<string | null>(null);
  const refused = gate.refused ?? null;
  const skipped =
    !refused && (Boolean(gate.skipped) || gate.commands.length === 0);

  async function toggle(repo: string, url: string | undefined) {
    if (!url) {
      return;
    }
    if (open === repo) {
      setOpen(null);
      return;
    }
    setOpen(repo);
    if (outputs[repo] !== undefined) {
      return;
    }
    try {
      const text = await fetchGateOutput(url);
      setOutputs((current) => ({ ...current, [repo]: text }));
    } catch (cause) {
      setError(
        cause instanceof Error ? cause.message : t("gateCard.couldNotLoadThe")
      );
    }
  }

  const result: CardResult | null = refused
    ? "fail"
    : skipped
      ? null
      : gate.ok
        ? "ok"
        : "fail";
  return (
    <TimelineCard
      icon={<ListChecks className="ic" aria-hidden="true" />}
      name={t("gateCard.checkpoint", { n: gate.number })}
      reference={gate.summary}
      meta={
        refused
          ? t(`gateCard.refused.${refused}`)
          : skipped
            ? t("gateCard.skippedNoChecksConfigured")
            : undefined
      }
      result={result}
      defaultOpen={!gate.ok || skipped || Boolean(refused)}
    >
      {gate.commands.length > 0 && (
        <ul className="gate-list">
          {gate.commands.map((command) => {
            const state = commandState(command);
            const expandable = Boolean(command.output_url) && !command.skipped;
            return (
              <li key={`${command.repo}-${command.cmd}`} className="gate-row">
                <div className="gate-line">
                  <span
                    className={`gate-dot ${state.className}`}
                    aria-hidden="true"
                  />
                  <span className="gate-repo mono">{command.repo}</span>
                  <span className="gate-cmd mono" title={command.cmd}>
                    {command.cmd}
                  </span>
                  <span className={`gate-state ${state.className}`}>
                    {state.label}
                  </span>
                  <span className="gate-time">
                    {formatMs(command.duration_ms)}
                  </span>
                  {expandable && (
                    <Button
                      variant="link"
                      className="gate-toggle"
                      aria-expanded={open === command.repo}
                      onClick={() =>
                        void toggle(command.repo, command.output_url)
                      }
                    >
                      {open === command.repo
                        ? t("gateCard.hideOutput")
                        : t("gateCard.output")}
                    </Button>
                  )}
                </div>
                <div className="gate-last mono">{command.summary_line}</div>
                {open === command.repo && (
                  <pre className="gate-output">
                    {outputs[command.repo] ??
                      (error ? error : t("common:general.loading"))}
                  </pre>
                )}
              </li>
            );
          })}
        </ul>
      )}
      {skipped && (
        <p className="gate-note">{t("gateCard.noProjectChecksAre")}</p>
      )}
    </TimelineCard>
  );
}
