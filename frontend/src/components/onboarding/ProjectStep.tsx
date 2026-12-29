import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { addProject, findProject } from "@/services/ProjectsService";
import { fetchBackup } from "@/services/MemoryService";
import type {
  BackupStatus,
  InitPlan,
  ProjectCard,
} from "@/globals/ts/types/ResInterfaces";
import FolderPicker from "@/components/project/folderPicker/FolderPicker";
import TrustStep from "@/components/project/trustStep/TrustStep";
import ImportMemory from "@/components/memory/importMemory/ImportMemory";
import { useProjectFolder } from "@/hooks/useProjectFolder";
import { folderName } from "@/utils/InitPlanUtils";
import Banner from "@/components/ui/banner/Banner";
import Button from "@/components/ui/button/Button";
import Field from "@/components/ui/field/Field";
import Spinner from "@/components/ui/spinner/Spinner";
import StepShell from "./StepShell";

export interface AddedProject {
  card: ProjectCard;
  /** The folder holds nothing yet: the first message asks about the vision. */
  empty: boolean;
  /** The folder was not a repo: chassis initialised git in it. */
  created: boolean;
}

/** A broad folder: only the terminal or the add-project modal can take it. */
function blockedBy(plan: InitPlan): "broad" | null {
  return plan.broad ? "broad" : null;
}

/**
 * Step 4: the first project. The folder is the one of the add-project wizard (`FolderPicker`); git
 * rules and checks take the defaults the plan suggests, and a memory chosen from the backup is
 * imported. "Add later" skips.
 */
export default function ProjectStep({
  onBack,
  onSkip,
  onAdded,
}: {
  onBack: () => void;
  onSkip: () => void;
  onAdded: (added: AddedProject) => void;
}) {
  const { t } = useTranslation("onboarding");
  // Every new project is asked; the onboarding has no separate step, so the choice is here.
  const [trusted, setTrusted] = useState<boolean | null>(null);
  const folder = useProjectFolder({
    onPlan: (planned) => {
      setCopyName(folderName(planned.root));
      setTrusted(null);
    },
    onReset: () => setTrusted(null),
  });
  const { plan, path, newRepo } = folder;
  const [adding, setAdding] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [memory, setMemory] = useState("");
  // A copy of a registered project takes a name of its own (the folder's, by default).
  const [copyName, setCopyName] = useState("");
  // The root whose memory the person said yes to replacing (never another folder's).
  const [replaceRoot, setReplaceRoot] = useState<string | null>(null);
  // A backup repository or a waiting .bundle: the import menu has something to list.
  const [backupStatus, setBackupStatus] = useState<BackupStatus | null>(null);
  const blocked = plan ? blockedBy(plan) : null;
  // The folder's memory has content: the chosen one replaces it only with an explicit yes for
  // this folder.
  const replaceOk = replaceRoot !== null && replaceRoot === plan?.root;
  const needsReplaceConfirm = Boolean(
    plan?.has_memory && plan.memory_has_content && memory && !replaceOk
  );
  const canImport = Boolean(
    backupStatus && (backupStatus.backup || backupStatus.restorable.length)
  );

  useEffect(() => {
    let active = true;
    fetchBackup().then(
      (found) => active && setBackupStatus(found),
      () => undefined
    );
    return () => {
      active = false;
    };
  }, []);
  const copyNameValue = copyName.trim();
  const copyTaken = Boolean(
    plan?.copy_of &&
    copyNameValue.toLocaleLowerCase() === plan.copy_of.name.toLocaleLowerCase()
  );
  const copyOk = !plan?.copy_of || (copyNameValue !== "" && !copyTaken);

  async function add() {
    if (!plan || blocked) {
      return;
    }
    const known = plan.already_registered;
    if (known) {
      // Already registered: it is the first project, nothing is added or initialised again.
      // The card carries whether its context is still empty (no extraction to offer when not).
      setAdding(true);
      setError(null);
      try {
        const card = await findProject(known.id);
        onAdded({
          card:
            card ??
            ({
              id: known.id,
              name: known.name,
              path: plan.root,
            } as ProjectCard),
          empty: !plan.has_material,
          created: false,
        });
      } catch (cause) {
        setError(
          cause instanceof Error ? cause.message : t("project.couldNotAdd")
        );
      } finally {
        setAdding(false);
      }
      return;
    }
    setAdding(true);
    setError(null);
    try {
      const card = await addProject(path.trim(), {
        newRepo,
        restore: memory || undefined,
        confirm: replaceOk,
        name: plan.copy_of ? copyNameValue : undefined,
        copyConfirmed: Boolean(plan.copy_of),
        git: plan.needs_conventions ? (plan.defaults_git ?? {}) : undefined,
        checks: plan.needs_conventions
          ? (plan.suggested_checks ?? [])
          : undefined,
        trusted: trusted ?? undefined,
      });
      onAdded({
        card,
        empty: newRepo || !plan.has_material,
        created: newRepo,
      });
    } catch (cause) {
      setError(
        cause instanceof Error ? cause.message : t("project.couldNotAdd")
      );
    } finally {
      setAdding(false);
    }
  }

  return (
    <StepShell
      error={error ?? folder.error}
      left={<Button onClick={onBack}>{t("back")}</Button>}
      right={
        <>
          <Button variant="link" disabled={adding} onClick={onSkip}>
            {t("project.later")}
          </Button>
          <Button
            variant="primary"
            disabled={
              adding ||
              folder.busy ||
              !plan ||
              blocked !== null ||
              needsReplaceConfirm ||
              !copyOk ||
              (!plan.already_registered && trusted === null)
            }
            onClick={() => void add()}
          >
            {adding ? (
              <>
                <Spinner label={t("project.adding")} />
                {t("project.adding")}
              </>
            ) : plan?.already_registered ? (
              t("project.useIt")
            ) : (
              t("project.add")
            )}
          </Button>
        </>
      }
    >
      <div className="onb-head">
        <h2 className="onb-head__title">{t("project.title")}</h2>
        <p className="onb-head__text">{t("project.intro")}</p>
      </div>
      <FolderPicker folder={folder} />
      {plan?.copy_of && (
        <>
          <Banner variant="warn" role="status">
            {t("project:addProjectModal.copyOf", {
              name: plan.copy_of.name,
            })}
          </Banner>
          <Field
            label={t("project:addProjectModal.copyName")}
            error={
              copyTaken ? t("project:addProjectModal.copyNameTaken") : undefined
            }
            wrap
            stack
          >
            <input
              className="padd__input"
              autoComplete="off"
              data-bwignore
              value={copyName}
              onChange={(event) => setCopyName(event.target.value)}
            />
          </Field>
        </>
      )}
      {blocked && (
        <Banner variant="warn" role="status">
          {t(`project.${blocked}`)}
        </Banner>
      )}
      {plan && !plan.already_registered && (
        <TrustStep
          items={plan.trust_items ?? []}
          onChoose={setTrusted}
          value={trusted}
        />
      )}
      <p className="onb-note">{t("project.defaultsNote")}</p>
      {plan?.has_memory && (
        <p className="onb-note">
          {t(
            canImport
              ? "project:addProjectModal.memoryStepExisting"
              : "project:addProjectModal.memoryKept"
          )}
        </p>
      )}
      {backupStatus && (
        <ImportMemory
          value={memory}
          onChange={(branch) => {
            setMemory(branch);
            setReplaceRoot(null);
          }}
          disabled={adding || blocked !== null}
          keeps={plan?.has_memory}
          status={backupStatus}
        />
      )}
      {plan?.has_memory && memory && plan.memory_has_content && (
        <>
          <Banner variant="warn">
            {t("project:addProjectModal.memoryReplaceWarning")}
          </Banner>
          <label>
            <input
              type="checkbox"
              className="onb-check"
              checked={replaceOk}
              onChange={(event) =>
                setReplaceRoot(event.target.checked ? plan.root : null)
              }
            />
            {t("project:addProjectModal.memoryReplaceConfirm")}
          </label>
        </>
      )}
      {plan?.has_memory && memory && !plan.memory_has_content && (
        <p className="onb-note">
          {t("project:addProjectModal.memoryStepTemplates")}
        </p>
      )}
    </StepShell>
  );
}
