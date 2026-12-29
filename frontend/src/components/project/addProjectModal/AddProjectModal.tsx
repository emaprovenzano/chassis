import "./AddProjectModal.scss";
import { useEffect, useState } from "react";
import { ArrowRight, CheckCircle } from "@phosphor-icons/react";
import { addProject } from "@/services/ProjectsService";
import { fetchBackup } from "@/services/MemoryService";
import type {
  BackupStatus,
  ProjectCard,
} from "@/globals/ts/types/ResInterfaces";
import { useTranslation } from "react-i18next";
import {
  ChecksForm,
  GitForm,
  ConventionsSummary,
  type CheckRow,
  type GitConventions,
} from "@/components/settings/conventionsForm/ConventionsForm";
import { openProject } from "@/services/RouteService";
import { errorText } from "@/services/ApiErrorService";
import { planMessageText } from "@/utils/PlanMessageUtils";
import { sequence, type Step } from "@/utils/AddProjectUtils";
import { buildTree, folderName } from "@/utils/InitPlanUtils";
import PlanTree from "@/components/project/planTree/PlanTree";
import FolderPicker from "@/components/project/folderPicker/FolderPicker";
import TrustStep from "@/components/project/trustStep/TrustStep";
import ImportMemory from "@/components/memory/importMemory/ImportMemory";
import { useProjectFolder } from "@/hooks/useProjectFolder";
import ModalHeader from "@/components/ui/modalHeader/ModalHeader";
import Banner from "@/components/ui/banner/Banner";
import Button from "@/components/ui/button/Button";
import Field from "@/components/ui/field/Field";
import Modal from "@/components/ui/modal/Modal";
import StepProgress from "@/components/ui/stepProgress/StepProgress";
import Spinner from "@/components/ui/spinner/Spinner";
import StatusText from "@/components/ui/statusText/StatusText";
import Hint from "@/components/ui/hint/Hint";

const DOCS_URL =
  "https://github.com/emaprovenzano/chassis/blob/main/backend/README.md#memory-settings-and-instructions";

interface Props {
  onAdded: () => void;
  onClose: () => void;
}

/**
 * Add a project in steps, one per screen: folder, what chassis will write, the
 * options, the confirmation, the result. Same API calls as the old long form.
 */
export default function AddProjectModal({ onAdded, onClose }: Props) {
  const { t } = useTranslation("project");
  const [step, setStep] = useState<Step>("folder");
  const [git, setGit] = useState<GitConventions>({});
  const [checks, setChecks] = useState<CheckRow[]>([]);
  const [broadOk, setBroadOk] = useState(false);
  const [applying, setApplying] = useState(false);
  const [applyError, setApplyError] = useState<string | null>(null);
  const [added, setAdded] = useState<ProjectCard | null>(null);
  // A memory chosen in the dropdown: it replaces the new `.chassis/` skeleton, or the one there.
  const [memory, setMemory] = useState("");
  // The root whose memory the person said yes to replacing (never another folder's).
  const [replaceRoot, setReplaceRoot] = useState<string | null>(null);
  // A backup repository or a waiting .bundle: the "Memory" step has something to ask.
  const [backupStatus, setBackupStatus] = useState<BackupStatus | null>(null);
  // A copy of a registered project: its own name, prefilled with the folder's.
  const [copyName, setCopyName] = useState("");
  // The person's trust choice; every new project is asked, even an empty folder.
  const [trusted, setTrusted] = useState<boolean | null>(null);
  const folder = useProjectFolder({
    onPlan: (planned) => {
      setBroadOk(false);
      setCopyName(folderName(planned.root));
      if (planned.needs_conventions) {
        setGit((current) =>
          Object.keys(current).length ? current : (planned.defaults_git ?? {})
        );
        setChecks((current) =>
          current.length ? current : (planned.suggested_checks ?? [])
        );
      }
    },
  });
  const { path, plan, newRepo, newFolder } = folder;
  const busy = folder.busy || applying;
  const error = applyError ?? folder.error;
  const setError = (value: string | null) =>
    value === null
      ? (setApplyError(null), folder.setError(null))
      : setApplyError(value);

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

  const canImport = Boolean(
    backupStatus && (backupStatus.backup || backupStatus.restorable.length)
  );
  const steps = sequence(plan, canImport);
  const at = steps.indexOf(step);

  async function apply() {
    setApplying(true);
    setError(null);
    try {
      const card = await addProject(path.trim(), {
        allowBroad: broadOk,
        newRepo,
        restore: memory || undefined,
        confirm: replaceOk,
        name: plan?.copy_of ? copyName.trim() : undefined,
        copyConfirmed: Boolean(plan?.copy_of),
        git: plan?.needs_conventions ? git : undefined,
        checks: plan?.needs_conventions
          ? checks.filter((row) => row.cmd.trim())
          : undefined,
        trusted: trusted ?? undefined,
      });
      setAdded(card);
      setStep("done");
      onAdded();
    } catch (cause) {
      setError(errorText(cause, t("addProjectModal.couldNotAdd")));
    } finally {
      setApplying(false);
    }
  }

  async function next() {
    if (step === "folder") {
      if (!path.trim()) {
        return;
      }
      const planned = plan ?? (await folder.showPlan(path));
      if (planned) {
        setStep(sequence(planned, canImport)[1]);
      }
      return;
    }
    if (step === "confirm") {
      await apply();
      return;
    }
    setStep(steps[at + 1]);
  }

  function back() {
    if (step === "done") {
      return;
    }
    setError(null);
    setStep(steps[at - 1]);
  }

  // The folder's memory has content: the chosen one replaces it only with an explicit yes for
  // this folder (never another one the person confirmed before changing the path).
  const replaceOk = replaceRoot !== null && replaceRoot === plan?.root;
  const needsReplaceConfirm = Boolean(
    plan?.has_memory && plan.memory_has_content && memory && !replaceOk
  );
  // A copy takes a name of its own (the folder's, by default), never the copied project's.
  const copyNameValue = copyName.trim();
  const copyTaken = Boolean(
    plan?.copy_of &&
    copyNameValue.toLocaleLowerCase() === plan.copy_of.name.toLocaleLowerCase()
  );
  const copyOk = !plan?.copy_of || (copyNameValue !== "" && !copyTaken);

  const canNext =
    !busy &&
    copyOk &&
    (step === "folder"
      ? Boolean(plan) && !plan?.already_registered && !newFolder && !error
      : step === "decide"
        ? Boolean(plan)
        : step === "rules"
          ? true
          : step === "memory"
            ? !needsReplaceConfirm
            : step === "trust"
              ? false
              : step === "confirm"
                ? Boolean(plan) && !(plan?.broad && !broadOk)
                : false);

  return (
    <Modal
      variant="action"
      className="add-modal modal--wizard"
      onClose={onClose}
      aria-label={t("shared.addProject")}
      data-step={at + 1}
    >
      <ModalHeader
        title={t("shared.addProject")}
        note={
          step === "done"
            ? undefined
            : plan
              ? t("addProjectModal.stepOf", {
                  n: at + 1,
                  total: steps.length - 1,
                })
              : t("addProjectModal.step", { n: at + 1 })
        }
        onClose={onClose}
      />
      {plan && step !== "done" && (
        <StepProgress
          current={at + 1}
          total={steps.length - 1}
          label={t("addProjectModal.stepOf", {
            n: at + 1,
            total: steps.length - 1,
          })}
        />
      )}
      <div className="modal__body add-modal__body">
        {step === "folder" && (
          <section className="add-step">
            <h3 className="add-step__title">{t("addProjectModal.folder")}</h3>
            <Hint>{t("addProjectModal.theFolderOfYour")}</Hint>
            <FolderPicker folder={folder} onOpen={onClose} />
          </section>
        )}

        {step === "decide" && plan && (
          <section className="add-step">
            <h3 className="add-step__title">{t("addProjectModal.toCheck")}</h3>
            <Hint>
              {plan.repair
                ? t("addProjectModal.repairing")
                : t("addProjectModal.settingUp")}{" "}
              <code className="mono">{plan.root}</code>.
            </Hint>
            {(plan.broad ? plan.warnings : []).map((warning) => (
              <Banner key={warning.code} variant="warn">
                {planMessageText(warning)}
              </Banner>
            ))}
            {plan.broad && (
              <label className="settings-check">
                <input
                  type="checkbox"
                  checked={broadOk}
                  onChange={(event) => setBroadOk(event.target.checked)}
                />
                <span>{t("addProjectModal.thisReallyIsOne")}</span>
              </label>
            )}
          </section>
        )}

        {step === "rules" && plan?.needs_conventions && (
          <>
            <section className="add-step">
              <h3 className="add-step__title">
                {t("addProjectModal.gitConventions")}
              </h3>
              <Hint>{t("addProjectModal.rulesAgentsFollowWhen")}</Hint>
              <GitForm value={git} onChange={setGit} />
            </section>
            <section className="add-step">
              <h3 className="add-step__title">
                {t("addProjectModal.verificationCommands")}
              </h3>
              <ChecksForm value={checks} onChange={setChecks} />
            </section>
          </>
        )}

        {step === "memory" && (
          <section className="add-step">
            <h3 className="add-step__title">
              {t("addProjectModal.memoryTitle")}
            </h3>
            <Hint>
              {plan?.has_memory
                ? t("addProjectModal.memoryStepExisting")
                : t("addProjectModal.memoryStepHint")}
            </Hint>
            <ImportMemory
              value={memory}
              onChange={(branch) => {
                setMemory(branch);
                setReplaceRoot(null);
              }}
              disabled={busy}
              keeps={plan?.has_memory}
              status={backupStatus ?? undefined}
            />
            {plan?.has_memory && memory && plan.memory_has_content && (
              <>
                <Banner variant="warn">
                  {t("addProjectModal.memoryReplaceWarning")}
                </Banner>
                <label className="settings-check">
                  <input
                    type="checkbox"
                    checked={replaceOk}
                    onChange={(event) =>
                      setReplaceRoot(event.target.checked ? plan.root : null)
                    }
                  />
                  <span>{t("addProjectModal.memoryReplaceConfirm")}</span>
                </label>
              </>
            )}
            {plan?.has_memory && memory && !plan.memory_has_content && (
              <Hint>{t("addProjectModal.memoryStepTemplates")}</Hint>
            )}
          </section>
        )}

        {step === "trust" && plan && (
          <TrustStep
            items={plan.trust_items ?? []}
            onChoose={(value) => {
              setTrusted(value);
              setStep("confirm");
            }}
          />
        )}

        {step === "confirm" && plan && (
          <section className="add-step">
            <h3 className="add-step__title">{t("common:general.confirm")}</h3>
            <Hint>
              {t("addProjectModal.chassisWillSetUp", {
                root: plan.root,
              })}
            </Hint>
            {memory && <Hint>{t("addProjectModal.importNote")}</Hint>}
            {plan.copy_of && (
              <>
                <Banner variant="warn" role="status">
                  {t("addProjectModal.copyOf", { name: plan.copy_of.name })}
                </Banner>
                <Field
                  label={t("addProjectModal.copyName")}
                  error={
                    copyTaken ? t("addProjectModal.copyNameTaken") : undefined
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
            {plan.has_memory && !memory && (
              <Hint>{t("addProjectModal.memoryKept")}</Hint>
            )}
            <PlanTree
              nodes={buildTree(
                memory
                  ? plan.steps.filter(
                      (step) => !step.path.startsWith(".chassis")
                    )
                  : plan.steps
              )}
            />
            <Hint>{t("addProjectModal.nothingOutsideThisList")}</Hint>
            {plan.needs_conventions &&
              (Object.values(git).some(Boolean) ||
                checks.some((row) => row.cmd.trim())) && (
                <>
                  <h4 className="add-step__sub">
                    {t("addProjectModal.gitConventions")}
                  </h4>
                  <ConventionsSummary git={git} checks={checks} />
                </>
              )}
            <a href={DOCS_URL} target="_blank" rel="noreferrer noopener">
              {t("addProjectModal.moreDetails")}
            </a>
          </section>
        )}

        {step === "done" && added !== null && (
          <section className="add-step add-step--done">
            <h3 className="add-step__title">
              <CheckCircle className="ic" weight="fill" aria-hidden="true" />
              {t("addProjectModal.isReady", { name: added.name })}
            </h3>
            {memory && (
              <StatusText variant="form-ok" role="status">
                {t("addProjectModal.memoryImported", { name: added.name })}
              </StatusText>
            )}
            <Hint>{t("addProjectModal.theFirstTimeClaude")}</Hint>
            {added.context_written === false ? (
              <Hint>
                {t("addProjectModal.gatherNext", {
                  action: t("gather:gatherContext.open"),
                })}
              </Hint>
            ) : null}
            <Hint className="mono">{added.path}</Hint>
          </section>
        )}

        {error && (
          <StatusText variant="form-error" role="alert">
            {error}
          </StatusText>
        )}
      </div>
      <footer className="modal-acts">
        <Button onClick={step === "done" || step === "folder" ? onClose : back}>
          {step === "done"
            ? t("common:general.close")
            : step === "folder"
              ? t("common:general.cancel")
              : t("common:general.back")}
        </Button>
        {step === "done" && added ? (
          <Button
            variant="primary"
            onClick={() => {
              onClose();
              openProject((added as ProjectCard).id);
            }}
          >
            {t("addProjectModal.openProject")}
          </Button>
        ) : step === "trust" ? null : (
          <Button
            variant="primary"
            disabled={!canNext}
            onClick={() => void next()}
          >
            {busy && <Spinner label={t("addProjectModal.adding")} />}
            {busy
              ? t("addProjectModal.adding")
              : step === "confirm"
                ? plan && plan.changes > 0
                  ? t("addProjectModal.applyAndAdd")
                  : t("addProjectModal.add")
                : t("addProjectModal.next")}
            <ArrowRight className="ic" aria-hidden="true" />
          </Button>
        )}
      </footer>
    </Modal>
  );
}
