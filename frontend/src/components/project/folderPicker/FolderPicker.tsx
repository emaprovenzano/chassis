import "./FolderPicker.scss";
import "@/components/project/addProjectModal/AddProjectModal.scss";
import { FolderOpen } from "@phosphor-icons/react";
import { useTranslation } from "react-i18next";
import type { TFunction } from "i18next";
import type { InitPlan } from "@/globals/ts/types/ResInterfaces";
import type { useProjectFolder } from "@/hooks/useProjectFolder";
import { errorText } from "@/services/ApiErrorService";
import { openProject } from "@/services/RouteService";
import Banner from "@/components/ui/banner/Banner";
import Button from "@/components/ui/button/Button";
import FolderDialogButton from "@/components/project/folderPicker/FolderDialogButton";

type Folder = ReturnType<typeof useProjectFolder>;

interface FolderPickerProps {
  folder: Folder;
  /** With it, a project that is already added gets an Open button; called before it opens. */
  onOpen?: () => void;
}

/** What chassis found in the folder, in one sentence. */
function planSentence(
  plan: InitPlan,
  path: string,
  newRepo: boolean,
  t: TFunction<"project">
): string {
  if (plan.repair) {
    return t("addProjectModal.alreadyConfigured");
  }
  if (newRepo) {
    return t("addProjectModal.newRepoWillBe", { root: plan.root });
  }
  const typed = path.trim().replace(/\/+$/, "");
  const memory = Boolean(plan.has_memory);
  if (typed !== plan.root) {
    const repo = plan.root.split("/").filter(Boolean).pop() ?? plan.root;
    const sub = typed.startsWith(`${plan.root}/`)
      ? typed.slice(plan.root.length + 1)
      : typed;
    return t(
      memory
        ? "addProjectModal.insideRepoMemory"
        : "addProjectModal.insideRepo",
      { root: plan.root, repo, sub }
    );
  }
  return t(
    memory ? "addProjectModal.repoFoundMemory" : "addProjectModal.repoFound",
    { root: plan.root }
  );
}

/**
 * The folder of the project: choose it, type it, see what chassis finds there, and pick one of
 * the other projects. Used by the add-project wizard (step 1) and the onboarding's project step.
 */
export default function FolderPicker({ folder, onOpen }: FolderPickerProps) {
  const { t } = useTranslation("project");
  const {
    path,
    plan,
    newFolder,
    newRepo,
    busy,
    error,
    suggestions,
    showPlan,
    pick,
    edit,
    initialiseHere,
  } = folder;
  return (
    <>
      <div className="padd__row">
        <FolderDialogButton
          onPick={pick}
          onError={(cause) =>
            folder.setError(
              errorText(cause, t("addProjectModal.couldNotOpenThe"))
            )
          }
        />
        <input
          className="padd__input mono"
          placeholder="/path/to/project"
          aria-label={t("addProjectModal.projectFolder")}
          value={path}
          onChange={(event) => edit(event.target.value)}
          onKeyDown={(event) =>
            event.key === "Enter" && path.trim() && void showPlan(path)
          }
        />
        <Button
          disabled={busy || !path.trim()}
          onClick={() => void showPlan(path)}
          title={t("addProjectModal.checkTheFolderAgain")}
        >
          {t("addProjectModal.checkGit")}
        </Button>
      </div>
      {newFolder && (
        <Banner
          variant="info"
          role="status"
          action={
            <Button size="sm" onClick={initialiseHere}>
              {t("addProjectModal.newProject")}
            </Button>
          }
        >
          {t("addProjectModal.notARepo")}
        </Banner>
      )}
      {plan && !error && plan.already_registered && (
        <Banner
          variant="info"
          role="status"
          action={
            onOpen && (
              <Button
                size="sm"
                onClick={() => {
                  onOpen();
                  openProject(plan.already_registered?.id ?? null);
                }}
              >
                {t("addProjectModal.openProject")}
              </Button>
            )
          }
        >
          {t("addProjectModal.alreadyAdded", {
            name: plan.already_registered.name,
          })}
        </Banner>
      )}
      {plan && !error && !plan.already_registered && (
        <Banner variant="success" light role="status">
          {planSentence(plan, path, newRepo, t)}
        </Banner>
      )}
      {suggestions.length > 0 && (
        <div className="add-others">
          <h4 className="add-step__sub">
            {t("addProjectModal.otherProjects")}
          </h4>
          <ul>
            {suggestions.map((item) => (
              <li key={item}>
                <button
                  type="button"
                  className="add-other"
                  title={item}
                  onClick={() => pick(item)}
                >
                  <FolderOpen className="ic" aria-hidden="true" />
                  <span className="add-other__name">
                    {item.split("/").filter(Boolean).pop() ?? item}
                  </span>
                  <span className="add-other__path">{item}</span>
                </button>
              </li>
            ))}
          </ul>
        </div>
      )}
    </>
  );
}
