import "./PlanCard.scss";
import {
  CheckCircle,
  Circle,
  CircleNotch,
  ListChecks,
} from "@phosphor-icons/react";
import type { PlanEntry } from "@/globals/ts/types/DataInterfaces";
import { useTranslation } from "react-i18next";
import Badge from "@/components/ui/badge/Badge";
import TimelineCard from "@/components/ui/timelineCard/TimelineCard";

/**
 * An ACP ``plan`` update: the agent's checklist. The complete list arrives with every update
 * (the protocol replaces it), so this is a plain render; it uses the todo list's status names.
 * Only a high or low priority is shown: "medium" is every item's default and says nothing.
 */
export default function PlanCard({ entries }: { entries: PlanEntry[] }) {
  const { t } = useTranslation("chat");
  const done = entries.filter((entry) => entry.status === "completed").length;
  return (
    <TimelineCard
      aria-label={t("planCard.plan")}
      icon={<ListChecks className="ic" aria-hidden="true" />}
      name={t("planCard.plan")}
      meta={entries.length > 0 ? `${done} / ${entries.length}` : undefined}
      defaultOpen
    >
      <ul className="plan-list">
        {entries.map((entry, index) => (
          <li
            key={`${index}-${entry.content}`}
            className={`plan-entry plan-entry--${entry.status}`}
          >
            {entry.status === "completed" ? (
              <CheckCircle
                className="ic plan-ic"
                weight="fill"
                aria-hidden="true"
              />
            ) : entry.status === "in_progress" ? (
              <CircleNotch className="ic plan-ic" aria-hidden="true" />
            ) : (
              <Circle className="ic plan-ic" aria-hidden="true" />
            )}
            <span className="plan-text">{entry.content}</span>
            {(entry.priority === "high" || entry.priority === "low") && (
              <Badge
                variant={entry.priority === "high" ? "attention" : "neutral"}
                className="plan-p"
              >
                {t(`planCard.${entry.priority}`)}
              </Badge>
            )}
          </li>
        ))}
        {entries.length === 0 && (
          <li className="plan-entry plan-entry--pending">
            {t("planCard.noStepsYet")}
          </li>
        )}
      </ul>
    </TimelineCard>
  );
}
