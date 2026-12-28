import { useEffect, useState } from "react";
import {
  fetchSuggestions,
  isNotARepo,
  planInit,
} from "@/services/ProjectsService";
import type { InitPlan } from "@/globals/ts/types/ResInterfaces";
import { errorText } from "@/services/ApiErrorService";
import i18n from "@/libs/lang/i18n";

/**
 * The folder of a project to add: the path, what chassis would do there (`planInit`), the other
 * projects it suggests, and the "not a repo: initialise git here" case. The add-project wizard
 * and the onboarding's project step share it; each keeps its own steps. The OS folder dialog is
 * `FolderDialogButton`.
 */
export function useProjectFolder(
  options: {
    /** Called with every new plan (the wizard fills its git rules and checks from it). */
    onPlan?: (plan: InitPlan) => void;
    /** Called when the folder changes or is checked again (the wizard resets its decisions). */
    onReset?: () => void;
  } = {}
) {
  const { onPlan, onReset } = options;
  const [path, setPath] = useState("");
  const [suggestions, setSuggestions] = useState<string[]>([]);
  const [plan, setPlan] = useState<InitPlan | null>(null);
  // The folder has no git: offered "git init here" (newFolder); once asked, newRepo rides along.
  const [newFolder, setNewFolder] = useState(false);
  const [newRepo, setNewRepo] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    fetchSuggestions().then(
      (list) =>
        active && setSuggestions(Array.isArray(list) ? list.slice(0, 5) : []),
      () => undefined
    );
    return () => {
      active = false;
    };
  }, []);

  async function showPlan(
    folder: string,
    repo: boolean = newRepo
  ): Promise<InitPlan | null> {
    setBusy(true);
    setError(null);
    setNewFolder(false);
    try {
      const planned = await planInit(folder.trim(), repo);
      setPlan(planned);
      onPlan?.(planned);
      return planned;
    } catch (cause) {
      setPlan(null);
      const notARepo = isNotARepo(cause);
      setNewFolder(notARepo);
      setError(
        notARepo
          ? null
          : errorText(cause, i18n.t("project:addProjectModal.couldNotCheck"))
      );
      return null;
    } finally {
      setBusy(false);
    }
  }

  function pick(folder: string) {
    setPath(folder);
    setNewRepo(false);
    void showPlan(folder, false);
  }

  /** The person typed in the path: whatever was planned no longer applies. */
  function edit(value: string) {
    setPath(value);
    setPlan(null);
    setNewRepo(false);
    setNewFolder(false);
    setError(null);
    onReset?.();
  }

  /** "Initialise git here": plan again for a new repo. */
  function initialiseHere() {
    setNewRepo(true);
    void showPlan(path, true);
  }

  return {
    path,
    plan,
    newFolder,
    newRepo,
    busy,
    error,
    setError,
    suggestions,
    showPlan,
    pick,
    edit,
    initialiseHere,
  };
}
