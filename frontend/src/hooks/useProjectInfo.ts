import { useEffect, useState } from "react";
import { fetchHealth } from "@/services/HealthService";
import { fetchMe, fetchProject } from "@/services/ProjectService";
import type { Health } from "@/globals/ts/types/ResInterfaces";
import { defaultLayout, type ProjectLayout } from "@/services/TodosService";
import { currentProjectId } from "@/services/RouteService";
import { tabTitle } from "@/utils/TabTitleUtils";
import {
  cachedProjectName,
  rememberProjectName,
} from "@/services/ProjectNameService";

/**
 * What the workbench knows about the project and the user: the project name (cached for the next
 * visit), its repos layout, the user's name, and the browser tab title.
 */
export function useProjectInfo(needsYou: number): {
  projectName: string;
  projectLayout: ProjectLayout;
  /** The name of the project folder: how a repo that is the root itself ("." ) is called. */
  rootName: string;
  /** The project folder's full path, for the session card's quick actions. */
  projectRoot: string;
  userName: string;
  setUserName: (name: string) => void;
} {
  const [health, setHealth] = useState<Health | null>(null);
  const [projectName, setProjectName] = useState(
    () => cachedProjectName(currentProjectId()) ?? "chassis"
  );
  const [projectLayout, setProjectLayout] = useState<ProjectLayout>(() =>
    defaultLayout("chassis")
  );
  const [rootName, setRootName] = useState("");
  const [projectRoot, setProjectRoot] = useState("");
  const [userName, setUserName] = useState("");

  useEffect(() => {
    let active = true;
    fetchHealth()
      .then((result) => {
        if (active) {
          setHealth(result);
        }
      })
      .catch(() => undefined);
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    let active = true;
    const fallback = "chassis";
    fetchProject()
      .then((project) => {
        if (active) {
          const name =
            typeof project.name === "string" && project.name.trim()
              ? project.name.trim()
              : fallback;
          setProjectName(name);
          setRootName(
            project.root?.split(/[\\/]/).filter(Boolean).at(-1) ?? ""
          );
          setProjectRoot(project.root ?? "");
          rememberProjectName(currentProjectId(), name);
          setProjectLayout({
            name,
            repos: Array.isArray(project.repos) ? project.repos : [],
            metaPath: project.meta_path || ".chassis",
          });
        }
      })
      .catch(() => {
        // Offline or a failed load: keep the name we have (from the last visit), never "chassis".
        if (active) {
          setProjectName(
            (current) =>
              current || cachedProjectName(currentProjectId()) || fallback
          );
        }
      });
    return () => {
      active = false;
    };
  }, [health]);

  useEffect(() => {
    let active = true;
    fetchMe()
      .then((me) => {
        if (active && typeof me.name === "string") {
          setUserName(me.name);
        }
      })
      .catch(() => undefined);
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    document.title = tabTitle(projectName, needsYou);
  }, [projectName, needsYou]);

  return {
    projectName,
    projectLayout,
    rootName,
    projectRoot,
    userName,
    setUserName,
  };
}
