import { CheckCircle, XCircle } from "@phosphor-icons/react";
import { useTranslation } from "react-i18next";
import type { RunSummary } from "@/globals/ts/types/ResInterfaces";
import type { SubagentInfo } from "@/globals/ts/types/DataInterfaces";
import { useNow } from "@/hooks/useNow";
import { useRevealTool } from "@/contexts/RevealToolContext";
import { formatClock } from "@/services/RunsService";
import SectionLabel from "@/components/ui/sectionLabel/SectionLabel";
import Spinner from "@/components/ui/spinner/Spinner";

interface SubagentsProps {
  run: RunSummary;
}

/** How long a subagent has been working, or how long it took once it is done. */
function subagentTime(agent: SubagentInfo, nowMs: number): string | null {
  const start = agent.started_at ? Date.parse(agent.started_at) : NaN;
  if (Number.isNaN(start)) {
    return null;
  }
  if (agent.status === "running") {
    return formatClock((nowMs - start) / 1000);
  }
  const end = agent.ended_at ? Date.parse(agent.ended_at) : NaN;
  return Number.isNaN(end) ? null : formatClock((end - start) / 1000);
}

function StatusGlyph({ agent }: { agent: SubagentInfo }) {
  const { t } = useTranslation("sessions");
  if (agent.status === "running") {
    return <Spinner label={t("sessionCard.subagentRunning")} />;
  }
  if (agent.status === "done") {
    return <CheckCircle weight="fill" aria-hidden="true" />;
  }
  return <XCircle weight="fill" aria-hidden="true" />;
}

/**
 * The subagents the session's agent launched, whatever it is: one row
 * each, spinner while running, and a click opens the call in the chat.
 */
export default function Subagents({ run }: SubagentsProps) {
  const { t } = useTranslation("sessions");
  const reveal = useRevealTool();
  const agents = run.subagents ?? [];
  const running = agents.filter((agent) => agent.status === "running").length;
  const nowMs = useNow(running > 0);
  if (agents.length === 0) {
    return null;
  }
  return (
    <section
      className="session-card__block"
      aria-label={t("sessionCard.subagentsLabel")}
    >
      <SectionLabel>
        <span>{t("sessionCard.subagents", { n: running })}</span>
      </SectionLabel>
      <ul className="session-card__subagents">
        {agents.map((agent) => {
          const time = subagentTime(agent, nowMs);
          return (
            <li key={agent.tool_use_id}>
              <button
                type="button"
                className="session-card__subagent"
                title={agent.description || agent.name}
                onClick={() => reveal.openSubagent(agent.tool_use_id)}
              >
                <span
                  className={`session-card__status is-${agent.status}`}
                  title={t(`sessionCard.status.${agent.status}`)}
                >
                  <StatusGlyph agent={agent} />
                </span>
                <span className="session-card__name">
                  {agent.name || agent.description}
                </span>
                {time && (
                  <span className="session-card__time mono">{time}</span>
                )}
                <span className="session-card__desc">{agent.description}</span>
              </button>
            </li>
          );
        })}
      </ul>
    </section>
  );
}
