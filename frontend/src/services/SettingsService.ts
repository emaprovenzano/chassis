export {
  getEditors,
  getProjectSettings,
  getSettings,
  putProjectSettings,
  putSettings,
} from "@/api/SettingsApi";

/** This project's settings changed in this document: the session card refreshes its rows. */
export const PROJECT_SETTINGS_CHANGED = "chassis:project-settings";

export function announceProjectSettings(): void {
  window.dispatchEvent(new Event(PROJECT_SETTINGS_CHANGED));
}
