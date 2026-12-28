import { useEffect, useState } from "react";
import type { EditorOption } from "@/globals/ts/types/DataInterfaces";
import { fetchAppSettings } from "@/services/ProjectsService";
import { APP_SETTINGS_CHANGED } from "@/services/AppSettingsService";

export interface EditorsState {
  /** The default editor command stored in the user memory (empty when none). */
  command: string;
  /** The executable found for the default; ``null`` when it is missing or unset. */
  resolved: string | null;
  /** The editors installed on this machine. */
  editors: EditorOption[];
}

// One read for every picker on screen; the Settings modal says when to read it again.
let pending: Promise<EditorsState | null> | null = null;
let last: EditorsState | null = null;

function read(again = false): Promise<EditorsState | null> {
  if (again) {
    pending = null;
  }
  pending ??= fetchAppSettings()
    .then((data) => {
      const value = {
        command: data.editor?.command ?? "",
        resolved: data.editor?.resolved ?? null,
        editors: data.editors ?? [],
      };
      last = value;
      return value;
    })
    .catch(() => {
      pending = null;
      return null;
    });
  return pending;
}

/**
 * The editors installed here and the default one: the session card reads this and
 * follows a change of the settings at once. The editor pickers ask `GET /api/editors` instead
 *: they need the list detected at the moment they open.
 */
export function useEditors(): EditorsState | null {
  const [state, setState] = useState<EditorsState | null>(() => last);
  useEffect(() => {
    let active = true;
    const load = (again = false) => {
      void read(again).then((value) => {
        if (active) {
          setState(value);
        }
      });
    };
    load();
    const onChange = () => load(true);
    window.addEventListener(APP_SETTINGS_CHANGED, onChange);
    return () => {
      active = false;
      window.removeEventListener(APP_SETTINGS_CHANGED, onChange);
    };
  }, []);
  return state;
}
