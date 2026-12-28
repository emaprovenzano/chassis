import { useEffect } from "react";
import { Outlet, useLocation, useNavigate } from "react-router";
import { fetchAppSettings } from "@/services/ProjectsService";
import { applyAppSettings } from "@/services/AppSettingsService";
import { currentProjectId, splitPath } from "@/services/RouteService";
import { tellShell } from "@/services/RouteService";
import type { ShellMessage } from "@/globals/ts/types/DataInterfaces";
import { useTabShortcuts } from "@/hooks/useTabShortcuts";
import { logNav } from "@/services/NavLogService";

/**
 * One project inside the shell's frame: the workbench, talking to the shell about its route.
 *
 * The router is mounted with the project as its basename, so the paths inside are exactly the
 * in-project routes and `useLocation()` gives them without the prefix.
 */
export default function ProjectFrame() {
  const projectId = currentProjectId();
  const navigate = useNavigate();
  const { pathname, search } = useLocation();
  const path = `${pathname}${search}`;
  useTabShortcuts();

  useEffect(() => {
    document.documentElement.classList.add("embedded");
  }, []);

  // The shell shows the route of the project in front: tell it where we are (never the reverse).
  useEffect(() => {
    if (projectId) {
      tellShell({ chassis: true, t: "path", id: projectId, path });
    }
  }, [projectId, path]);

  useEffect(() => {
    function onMessage(event: MessageEvent) {
      const data = event.data as ShellMessage | undefined;
      if (
        event.origin !== window.location.origin ||
        !data?.chassis ||
        data.t !== "goto" ||
        !projectId
      ) {
        return;
      }
      const here = splitPath(window.location.pathname + window.location.search);
      if (here.projectId !== projectId) {
        window.location.reload(); // a frame shows one project; another one is the shell's business
        return;
      }
      logNav("frame", `goto to=${data.path} here=${here.path}`);
      if (data.path !== here.path) {
        navigate(data.path);
      }
    }
    window.addEventListener("message", onMessage);
    return () => window.removeEventListener("message", onMessage);
  }, [projectId, navigate]);

  useEffect(() => {
    fetchAppSettings().then(applyAppSettings, () => undefined);
  }, []);

  return projectId ? <Outlet /> : null;
}
