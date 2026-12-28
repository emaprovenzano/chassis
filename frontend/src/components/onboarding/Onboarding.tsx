import "./Onboarding.scss";
import { useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import type { RestoreResult } from "@/globals/ts/types/ResInterfaces";
import type { ConnectionInfo } from "@/globals/ts/types/ResInterfaces";
import i18n, { setLanguage } from "@/libs/lang/i18n";
import { LANGUAGES } from "@/libs/lang/languages";
import { openProject } from "@/services/RouteService";
import {
  fetchAppSettings,
  putAppSettings,
  refreshProjects,
} from "@/services/ProjectsService";
import { useTheme } from "@/hooks/useTheme";
import {
  defaultEffort,
  effortOptions,
  rememberChoice,
} from "@/services/SessionsService";
import Modal from "@/components/ui/modal/Modal";
import ModalHeader from "@/components/ui/modalHeader/ModalHeader";
import StepProgress from "@/components/ui/stepProgress/StepProgress";
import AgentsStep from "./AgentsStep";
import DoneStep from "./DoneStep";
import MemoryStep from "./MemoryStep";
import ModelsStep, { type AgentChoice } from "./ModelsStep";
import { saveDraftFor } from "@/hooks/usePersistedDraft";
import ProjectStep, { type AddedProject } from "./ProjectStep";
import YouStep, { type YouData } from "./YouStep";

const STEPS = 6;

/** A language's name inside a sentence: Italian writes it in lower case ("in italiano"). */
function languageInText(code: string): string {
  const name = LANGUAGES.find((item) => item.code === code)?.name ?? code;
  return code === "it" ? name.toLocaleLowerCase("it") : name;
}

interface OnboardingProps {
  connections: ConnectionInfo[];
  onRefreshConnections: () => void;
  /** The onboarding is over (the flag is written): the shell shows what is behind it. */
  onFinished: () => void;
  /** The projects list changed (the first project was added). */
  onProjectAdded: () => void;
}

/**
 * The first run, in six steps: memory (it creates the user memory, or restores it), you
 * (name, language and theme, saved in that memory), agents, models, the first project, and a first
 * message for the orchestrator. Each step writes through the settings the app already has; "Skip"
 * and the end both write `[user] onboarded`, so it is shown once. The language chosen in step 2
 * applies to the interface at once.
 */
export default function Onboarding({
  connections,
  onRefreshConnections,
  onFinished,
  onProjectAdded,
}: OnboardingProps) {
  const { t } = useTranslation("onboarding");
  const { setTheme } = useTheme();
  const [step, setStep] = useState(1);
  const [you, setYou] = useState<YouData>({
    language: LANGUAGES.some((item) => item.code === i18n.language)
      ? i18n.language
      : "en",
    name: "",
  });
  const [agent, setAgent] = useState<AgentChoice | null>(null);
  const [picked, setPicked] = useState<string[]>([]);
  const [extraction, setExtraction] = useState<AgentChoice | null>(null);
  const [backup, setBackup] = useState("");
  const [restored, setRestored] = useState<RestoreResult | null>(null);
  const [added, setAdded] = useState<AddedProject | null>(null);
  const [suggest, setSuggest] = useState(true);

  function change(next: YouData) {
    if (next.language !== you.language) {
      void setLanguage(next.language);
    }
    setYou(next);
  }

  function go(to: number) {
    setStep(to);
  }

  /** A restored user memory prefills the "You" step with what it holds (still editable). */
  async function restoredUser(result: RestoreResult) {
    setRestored(result);
    if (!result.user) {
      return;
    }
    const held = (await fetchAppSettings().catch(() => null))?.identity;
    if (!held) {
      return;
    }
    if (held.theme === "light" || held.theme === "dark") {
      setTheme(held.theme);
    }
    const language = LANGUAGES.find(
      (item) => item.code === held.language
    )?.code;
    if (language) {
      void setLanguage(language);
    }
    setYou((current) => ({
      language: language ?? current.language,
      name: held.name ?? current.name,
    }));
  }

  function projectAdded(result: AddedProject | null) {
    setAdded(result);
    if (result) {
      onProjectAdded();
    }
    go(6);
  }

  const connection = connections.find((item) => item.id === agent?.connection);
  const linked = connections.filter(
    (item) => item.available && picked.includes(item.harness)
  );
  const readyNames = linked.map((item) => item.label);
  const extractionConnection = connections.find(
    (item) => item.id === extraction?.connection
  );

  const summary = useMemo(
    () => ({
      user: restored?.user
        ? t("done.userRestored")
        : t("done.userCreated", {
            language: languageInText(you.language),
          }),
      agents:
        readyNames.length === 0
          ? t("done.noAgent")
          : connection && agent?.model
            ? t("done.agents", {
                count: readyNames.length,
                names: readyNames.join(", "),
                agent: connection.label,
                model: agent.model,
              })
            : t("done.agentsNoModel", {
                count: readyNames.length,
                names: readyNames.join(", "),
              }),
      extraction:
        extractionConnection && extraction?.model
          ? t("done.extraction", {
              agent: extractionConnection.label,
              model: extraction.model,
            })
          : null,
      backup: backup.trim()
        ? t("done.backup", {
            name:
              backup
                .trim()
                .split(/[/:]/)
                .filter(Boolean)
                .pop()
                ?.replace(/\.git$/, "") ?? backup.trim(),
          })
        : null,
      suggestion:
        added && suggest && !added.card.context_written
          ? t("done.suggestion", { name: added.card.name })
          : null,
      project: added
        ? {
            name: added.card.name,
            empty: added.empty,
            created: added.created,
            contextWritten: Boolean(added.card.context_written),
          }
        : null,
    }),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [
      restored,
      you.language,
      connection,
      agent,
      extraction,
      backup,
      added,
      suggest,
      t,
    ]
  );

  /** Close the onboarding for good and open the project home; with the suggestion on, its
   *  composer already holds the message (the home's own draft, not sent, no session created). */
  async function finish() {
    if (added && agent && connection) {
      const efforts = effortOptions(connections, connection.id, agent.model);
      const effort = defaultEffort(efforts, connection.default_effort);
      rememberChoice(added.card.name, "reasoning", {
        model: `${connection.id}|${agent.model}`,
        effort,
      });
      if (suggest && !added.card.context_written) {
        saveDraftFor(
          added.card.id,
          "home",
          added.empty ? t("done.messageEmpty") : t("done.messageFiles")
        );
      }
    }
    await putAppSettings({ onboarded: true });
    if (added) {
      // The first project is in the registry: the Home shows it now, not after the next poll.
      await refreshProjects();
    }
    onFinished();
    if (added) {
      openProject(added.card.id);
    }
  }

  const label = t("stepOf", { n: step, total: STEPS });
  return (
    <Modal
      variant="action"
      className="modal--wizard onboarding"
      aria-label={t("title")}
    >
      <ModalHeader title={t("title")} note={label} />
      <StepProgress current={step} total={STEPS} label={label} />
      {step === 1 && (
        <MemoryStep
          backup={backup}
          onBackup={setBackup}
          onNext={() => go(2)}
          onRestored={(result) => void restoredUser(result)}
        />
      )}
      {step === 2 && (
        <YouStep value={you} onChange={change} onNext={() => go(3)} />
      )}
      {step === 3 && (
        <AgentsStep
          connections={connections}
          onRefresh={onRefreshConnections}
          picked={picked}
          onPicked={setPicked}
          onBack={() => go(2)}
          onNext={() => go(4)}
        />
      )}
      {step === 4 && (
        <ModelsStep
          linked={linked}
          choice={agent}
          onChoice={setAgent}
          extraction={extraction}
          onExtraction={setExtraction}
          onBack={() => go(3)}
          onNext={() => go(5)}
        />
      )}
      {step === 5 && (
        <ProjectStep
          onBack={() => go(4)}
          onSkip={() => projectAdded(null)}
          onAdded={projectAdded}
        />
      )}
      {step === 6 && (
        <DoneStep
          summary={summary}
          suggest={suggest}
          onSuggest={setSuggest}
          onOpen={finish}
        />
      )}
    </Modal>
  );
}
