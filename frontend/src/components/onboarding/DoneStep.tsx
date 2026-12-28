import { useState } from "react";
import { Check } from "@phosphor-icons/react";
import { useTranslation } from "react-i18next";
import Button from "@/components/ui/button/Button";
import Spinner from "@/components/ui/spinner/Spinner";
import Switch from "@/components/ui/switch/Switch";
import StepShell from "./StepShell";

export interface Summary {
  user: string;
  agents: string;
  extraction: string | null;
  suggestion: string | null;
  backup: string | null;
  project: {
    name: string;
    empty: boolean;
    created: boolean;
    /** The memory or context holds more than its empty templates: no extraction to offer. */
    contextWritten: boolean;
  } | null;
}

/**
 * Step 6: what was done, one line each with a check, and the suggestion to extract the context of
 * the project (on by default). The button closes the onboarding and opens the project; with the
 * suggestion on, its first session is waiting with the message already in the composer.
 */
export default function DoneStep({
  summary,
  suggest,
  onSuggest,
  onOpen,
}: {
  summary: Summary;
  suggest: boolean;
  onSuggest: (next: boolean) => void;
  onOpen: () => Promise<void>;
}) {
  const { t } = useTranslation("onboarding");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const project = summary.project;

  async function open() {
    setBusy(true);
    setError(null);
    try {
      await onOpen();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : t("done.couldNotOpen"));
      setBusy(false);
    }
  }

  const lines = [
    summary.user,
    summary.agents,
    summary.extraction,
    summary.suggestion,
    summary.backup,
    project
      ? project.created
        ? t("done.projectCreated", { name: project.name })
        : t("done.projectAdded", { name: project.name })
      : t("done.noProject"),
  ].filter((line): line is string => Boolean(line));

  return (
    <StepShell
      error={error}
      right={
        <Button variant="primary" disabled={busy} onClick={() => void open()}>
          {busy ? (
            <>
              <Spinner label={t("saving")} />
              {t("saving")}
            </>
          ) : project ? (
            t("done.open")
          ) : (
            t("done.start")
          )}
        </Button>
      }
    >
      <ul className="onb-done">
        {lines.map((line) => (
          <li key={line}>
            <Check
              className="ic onb-done__ok"
              weight="bold"
              aria-hidden="true"
            />
            <span>{line}</span>
          </li>
        ))}
      </ul>
      {project &&
        (project.contextWritten ? (
          <p className="onb-note">{t("done.contextPresent")}</p>
        ) : (
          <div className="onb-suggest">
            <p className="onb-suggest__text">
              {t(project.empty ? "done.suggestEmpty" : "done.suggestFiles", {
                name: project.name,
              })}
            </p>
            <Switch
              checked={suggest}
              onChange={onSuggest}
              label={t("done.suggestSwitch")}
            />
          </div>
        ))}
    </StepShell>
  );
}
