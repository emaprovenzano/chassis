import { useEffect, useState } from "react";
import type { Settings } from "@/globals/ts/types/ResInterfaces";
import { getSettings } from "@/services/SettingsService";

export interface SettingsController {
  settings: Settings | null;
  setSettings: (settings: Settings) => void;
}

/** Load the role/model settings once; saving from the settings view updates it. */
export function useSettings(): SettingsController {
  const [settings, setSettings] = useState<Settings | null>(null);

  useEffect(() => {
    let active = true;
    getSettings()
      .then((next) => {
        if (active) {
          setSettings(next);
        }
      })
      .catch(() => {
        // Settings are optional for the UI: role hints just stay hidden.
      });
    return () => {
      active = false;
    };
  }, []);

  return { settings, setSettings };
}
