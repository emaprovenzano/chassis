import "./StartStages.scss";
import { useTranslation } from "react-i18next";
import { Check } from "@phosphor-icons/react";
import Spinner from "@/components/ui/spinner/Spinner";
import type { StartStage } from "@/contexts/StartingSessionContext";

interface StartStagesProps {
  /** The agent's name, from the connection the session starts on. */
  agent: string;
  stage: StartStage;
}

/** The three lines of a session's start, as they happen. */
export default function StartStages({ agent, stage }: StartStagesProps) {
  const { t } = useTranslation("home");
  const waiting = stage === "waiting";
  const lines = [
    {
      key: "agent",
      label: t("startStages.agent", { agent }),
      done: waiting,
      active: !waiting,
    },
    { key: "session", label: t("startStages.session"), done: waiting },
    {
      key: "waiting",
      label: t("startStages.waiting"),
      done: false,
      active: waiting,
    },
  ];
  return (
    <ol className="start-stages" aria-live="polite">
      {lines.map((line) => {
        const state = line.done ? "done" : line.active ? "active" : "pending";
        return (
          <li key={line.key} className={`start-stages__line is-${state}`}>
            <span className="start-stages__mark" aria-hidden="true">
              {line.done ? (
                <Check className="ic" weight="bold" />
              ) : line.active ? (
                <Spinner label={line.label} />
              ) : null}
            </span>
            <span>{line.label}</span>
          </li>
        );
      })}
    </ol>
  );
}
