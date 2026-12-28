import { createBrowserRouter, Navigate } from "react-router";
import type { RouteObject } from "react-router";
import { currentProjectId, isEmbedded } from "@/services/RouteService";
import App from "@/App";
import ProjectFrame from "@/routes/ProjectFrame";
import ShellRoot from "@/routes/ShellRoot";
import ShellPage from "@/pages/shell/ShellPage";
import AddProjectPage from "@/pages/addProject/AddProjectPage";
import ProjectPage from "@/pages/project/ProjectPage";

/** The top page: Home, the add-project screen and the tab strip (`Shell` reads `/p/<id>/<inner>`). */
export const shellPages: RouteObject[] = [
  { index: true, element: <ShellPage /> },
  { path: "add", element: <AddProjectPage /> },
  { path: "p/:projectId/*", element: <ShellPage /> },
  { path: "*", element: <Navigate to="/" replace /> },
];

/** The screens of one project inside its frame (paths relative to the `/p/<id>` basename). */
export const framePages: RouteObject[] = [
  { index: true, element: <ProjectPage /> },
  { path: "s/:runId", element: <ProjectPage /> },
  { path: "file/*", element: <ProjectPage /> },
  { path: "memory/*", element: <ProjectPage /> },
  { path: "todo/:todoId/start", element: <ProjectPage /> },
  { path: "recap", element: <ProjectPage /> },
  { path: "*", element: <Navigate to="/" replace /> },
];

/** `App` is the root route; the shell (top page) or the project frame (iframe) is its layout. */
export function appRoutes(embedded: boolean): RouteObject[] {
  return [
    {
      path: "/",
      element: <App />,
      children: [
        embedded
          ? { element: <ProjectFrame />, children: framePages }
          : { element: <ShellRoot />, children: shellPages },
      ],
    },
  ];
}

const embedded = isEmbedded();
const projectId = currentProjectId();

export default createBrowserRouter(appRoutes(embedded), {
  basename: embedded && projectId ? `/p/${projectId}` : undefined,
});
