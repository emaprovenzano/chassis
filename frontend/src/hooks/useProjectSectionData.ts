import { useEffect, useRef, useState } from "react";
import type {
  BackupStatus,
  ProjectInfo,
} from "@/globals/ts/types/ResInterfaces";
import { fetchProject } from "@/services/ProjectService";
import { fetchBackup } from "@/services/MemoryService";
import {
  getProjectSettings,
  PROJECT_SETTINGS_CHANGED,
} from "@/services/SettingsService";
import type { ProjectEditorRow } from "@/hooks/useProjectEditors";

/** What Settings › Progetto needs, read once when Settings opens. */
export interface ProjectSectionData {
  info: ProjectInfo | null;
  backupStatus: BackupStatus | null;
  editors: ProjectEditorRow[];
}

/**
 * The project's own settings data, read before the section is shown: the section then opens at
 * its final height instead of growing as three answers arrive. `null` until all three
 * requests settle; a failed one gives its empty value. A save reloads them: the
 * previous data stays on screen while the new answer arrives.
 */
export function useProjectSectionData(): ProjectSectionData | null {
  const [data, setData] = useState<ProjectSectionData | null>(null);
  // The newest request wins: a slower, older answer never overwrites it (as in EditorPicker).
  const request = useRef(0);
  useEffect(() => {
    let active = true;
    const load = () => {
      const id = ++request.current;
      void Promise.allSettled([
        fetchProject(),
        fetchBackup(),
        getProjectSettings(),
      ]).then(([project, backup, settings]) => {
        if (!active || id !== request.current) {
          return;
        }
        setData({
          info: project.status === "fulfilled" ? project.value : null,
          backupStatus: backup.status === "fulfilled" ? backup.value : null,
          editors:
            settings.status === "fulfilled"
              ? (settings.value.editors ?? [])
              : [],
        });
      });
    };
    load();
    window.addEventListener(PROJECT_SETTINGS_CHANGED, load);
    return () => {
      active = false;
      // An answer still in flight from this mount is stale.
      request.current += 1;
      window.removeEventListener(PROJECT_SETTINGS_CHANGED, load);
    };
  }, []);
  return data;
}
