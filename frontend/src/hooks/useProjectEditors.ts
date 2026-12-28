import { useEffect, useState } from "react";
import { getProjectSettings } from "@/services/SettingsService";
import { PROJECT_SETTINGS_CHANGED } from "@/services/SettingsService";

export interface ProjectEditorRow {
  /** A folder inside the project, relative to its root; "." is the root itself. */
  path: string;
  editor: string;
}

/** The editor rows of this project on this machine; follows a save in Settings. */
export function useProjectEditors(): ProjectEditorRow[] {
  const [rows, setRows] = useState<ProjectEditorRow[]>([]);
  useEffect(() => {
    let active = true;
    const load = () => {
      void getProjectSettings()
        .then((data) => {
          if (active) {
            setRows(data.editors ?? []);
          }
        })
        .catch(() => undefined);
    };
    load();
    window.addEventListener(PROJECT_SETTINGS_CHANGED, load);
    return () => {
      active = false;
      window.removeEventListener(PROJECT_SETTINGS_CHANGED, load);
    };
  }, []);
  return rows;
}
