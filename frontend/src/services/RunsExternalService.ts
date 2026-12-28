import type { RunSummary } from "@/globals/ts/types/ResInterfaces";
import i18n from "@/libs/lang/i18n";
import { bodyOf, failWithToast, statusOf } from "@/services/ApiErrorService";
import { OpRes, type OpFail } from "@/utils/enums/ActionOps";
import { showErrorToast } from "@/utils/feedback/ToastUtils";

export function isExternal(run: RunSummary): boolean {
  return run.kind === "external";
}

/** Badge text for an external run: where it was opened, ``terminal`` by default. */
export function externalLabel(run: RunSummary): string {
  const kind = run.external_kind?.toLowerCase() ?? "";
  return kind.includes("vscode") || kind.includes("vs-code")
    ? "vscode"
    : "terminal";
}

/**
 * Hide external runs already taken over by a chassis session present in the
 * list, so the pair shows as one node; the history stays reachable from it.
 */
export function mergeResumed(runs: RunSummary[]): RunSummary[] {
  const ids = new Set(runs.map((run) => run.run_id));
  return runs.filter(
    (run) => !(isExternal(run) && run.resumed_as && ids.has(run.resumed_as))
  );
}

interface ConflictBody {
  detail?: string;
  pid?: number | null;
}

/** The session is open in a terminal: the caller asks the user, then asks again with a take-over. */
export interface TakeoverOutcome {
  needsTakeover: true;
  pid: number | null;
}

export function needsTakeover(
  result: RunSummary | TakeoverOutcome | OpFail
): result is TakeoverOutcome {
  return typeof result === "object" && "needsTakeover" in result;
}

/**
 * A call that opens an external session in chassis (reopen, resume): the run, a request for the
 * user's take-over (409 `external_session_live`), or `OpRes.fail` after the toast.
 */
export async function takeoverOutcome(
  call: () => Promise<RunSummary>,
  takeover: boolean,
  knownPid: number | null,
  fallback: string
): Promise<RunSummary | TakeoverOutcome | OpFail> {
  try {
    return await call();
  } catch (cause) {
    if (statusOf(cause) === 409) {
      const body = bodyOf<ConflictBody>(cause) ?? {};
      const pid = body.pid ?? knownPid;
      if (body.detail === "external_session_live" && !takeover) {
        return { needsTakeover: true, pid };
      }
      if (body.detail === "external_session_still_running") {
        showErrorToast(
          pid
            ? i18n.t("chat:closedBar.externalRunningPid", { pid })
            : i18n.t("chat:closedBar.externalRunning")
        );
        return OpRes.fail;
      }
    }
    return failWithToast(cause, fallback);
  }
}
