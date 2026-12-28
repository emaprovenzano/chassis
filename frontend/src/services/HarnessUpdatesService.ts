import type {
  ConnectionInfo,
  HarnessUpdate,
} from "@/globals/ts/types/ResInterfaces";
import i18n from "@/libs/lang/i18n";
import { fetchHarnessUpdates, updateHarness } from "@/services/SessionsService";
import { safeStorage } from "@/utils/StorageUtils";
import { showInfoToast } from "@/utils/feedback/ToastUtils";

/** The version toasted for a harness: the same version never arrives twice. */
const SEEN_PREFIX = "chassis:update-seen:";
const POLL_MS = 1_000;
/** An installer is never killed; the UI waits this long before it stops asking. */
const POLL_MAX_MS = 15 * 60 * 1_000;

/**
 * Run one CLI's updater and follow its state until it is done or failed.
 *
 * The route answers at once ("running"): the install can take minutes, so the modal asks the
 * results again until the exit code is known. An aborted signal (the modal closed) stops the
 * asking; the run itself keeps going on the server.
 */
export async function runHarnessUpdate(
  id: string,
  signal?: AbortSignal
): Promise<HarnessUpdate> {
  let row = await updateHarness(id);
  const started = Date.now();
  while (
    row.status === "running" &&
    !signal?.aborted &&
    Date.now() - started < POLL_MAX_MS
  ) {
    await new Promise((done) => setTimeout(done, POLL_MS));
    if (signal?.aborted) {
      break;
    }
    const rows = await fetchHarnessUpdates();
    row = rows.find((item) => item.harness === id) ?? row;
  }
  return row;
}

/**
 * One toast per new CLI version, when the app loads, for a harness the user has a connection for.
 *
 * The version is remembered in local storage so a reload does not toast it again. The action opens
 * Settings › Provider on that connection.
 */
export async function announceHarnessUpdates(
  connections: ConnectionInfo[],
  open: (connectionId: string) => void
): Promise<void> {
  let rows: HarnessUpdate[];
  try {
    rows = await fetchHarnessUpdates();
  } catch {
    return; // an update check that failed is not the person's problem at load time
  }
  const storage = safeStorage();
  const announced = new Set<string>();
  for (const row of rows) {
    if (!row.available || !row.latest || announced.has(row.harness)) {
      continue;
    }
    const connection = connections.find(
      (item) => item.harness === row.harness && item.available
    );
    if (!connection) {
      continue;
    }
    announced.add(row.harness);
    const key = `${SEEN_PREFIX}${row.harness}`;
    if (storage?.getItem(key) === row.latest) {
      continue;
    }
    showInfoToast(
      i18n.t("settings:providersList.updateAvailable", {
        agent: row.label,
        latest: row.latest,
        installed: row.installed ?? "?",
      }),
      {
        label: i18n.t("settings:providersList.openAction"),
        onAction: () => open(connection.id),
      }
    );
    storage?.setItem(key, row.latest);
  }
}
