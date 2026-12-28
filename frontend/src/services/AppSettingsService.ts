import type { AppSettingsData } from "@/globals/ts/types/ResInterfaces";
import { putAppSettings } from "@/api/ProjectsApi";
import i18n, { setLanguage } from "@/libs/lang/i18n";
import { isSupportedLanguage, storedLanguage } from "@/libs/lang/languages";

/**
 * App-level settings live in the user's `config.toml`, shared by every project. What the server
 * has wins; a browser that already had a choice and finds the server empty hands it over once.
 */
export function applyAppSettings(data: AppSettingsData): void {
  if (data.language && isSupportedLanguage(data.language)) {
    if (i18n.language !== data.language) {
      void setLanguage(data.language);
    }
  } else if (storedLanguage()) {
    void putAppSettings({ language: i18n.language }).catch(() => undefined);
  }
}

/** Remember a choice in `config.toml`; the local copy already applies, so failures are silent. */
export function saveAppSetting(
  patch: Parameters<typeof putAppSettings>[0]
): void {
  void putAppSettings(patch).catch(() => undefined);
}

/** The app settings changed in this document: whoever reads them (the session card) refreshes. */
export const APP_SETTINGS_CHANGED = "chassis:app-settings";

export function announceAppSettings(): void {
  window.dispatchEvent(new Event(APP_SETTINGS_CHANGED));
}
