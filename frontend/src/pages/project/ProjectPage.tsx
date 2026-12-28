import { useMemo } from "react";
import { useLocation } from "react-router";
import WorkbenchPage from "@/pages/workbench/WorkbenchPage";
import { parseLocation } from "@/utils/UrlStateUtils";

/**
 * The screens of one project, as the URL names them (`/p/<id><inner>`; the router strips the
 * project prefix, so the paths are the in-project routes).
 *
 * `parseLocation` stays the one definition of the URL format: every route renders this
 * component and it reads the current location, so an old link cannot mean a different screen.
 */
export default function ProjectPage() {
  const { pathname, search } = useLocation();
  const location = useMemo(
    () => parseLocation(`${pathname}${search}`),
    [pathname, search]
  );
  return <WorkbenchPage location={location} />;
}
