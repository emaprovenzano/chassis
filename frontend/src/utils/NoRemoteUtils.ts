import i18n from "@/libs/lang/i18n";
import type { SyncOverview } from "@/globals/ts/types/ResInterfaces";

const DISMISS_PREFIX = "chassis.noRemote.";

/** A dismissed "stored only on this machine" notice comes back after a week. */
export const NO_REMOTE_REPEAT_MS = 7 * 24 * 60 * 60 * 1000;

export function noRemoteDismissed(key: string, now = Date.now()): boolean {
  try {
    const at = Number(window.localStorage.getItem(DISMISS_PREFIX + key));
    return at > 0 && now - at < NO_REMOTE_REPEAT_MS;
  } catch {
    return false;
  }
}

export function dismissNoRemote(key: string, now = Date.now()): void {
  try {
    window.localStorage.setItem(DISMISS_PREFIX + key, String(now));
  } catch {
    // The notice then comes back on the next load.
  }
}

/**
 * The stores that have a repo but are saved nowhere: no backup repository and no remote of their
 * own. The user's, and the project's when there is one.
 */
export function storesWithoutRemote(
  overview: SyncOverview,
  projectId: string | null
): { key: string; label: string }[] {
  if (overview.backup) return [];
  const stores = [
    {
      key: "user",
      label: i18n.t("common:general.userMemory"),
      status: overview.user,
    },
    ...(projectId
      ? [
          {
            key: `project.${projectId}`,
            label: i18n.t("memory:syncBar.projectMemory"),
            status: overview.projects[projectId],
          },
        ]
      : []),
  ];
  return stores
    .filter((store) => store.status?.repo && !store.status.remote)
    .map(({ key, label }) => ({ key, label }));
}
