import { useState, type ReactNode } from "react";
import type { RunSummary } from "@/globals/ts/types/ResInterfaces";
import { needsTakeover } from "@/services/RunsExternalService";
import { resumeRun } from "@/services/RunsService";
import { OpRes } from "@/utils/enums/ActionOps";
import TakeoverDialog from "@/components/sessions/takeoverDialog/TakeoverDialog";
import { useTranslation } from "react-i18next";

interface Options {
  onResumed: (run: RunSummary) => void;
  returnFocus?: () => HTMLElement | null;
}

export interface ContinueExternal {
  start: (run: RunSummary) => void;
  /** Dialog to render next to the caller's UI. */
  dialog: ReactNode;
  busy: boolean;
  progress: string | null;
}

/** Continue an external session in chassis: direct resume, or confirm and take over. */
export function useContinueExternal({
  onResumed,
  returnFocus,
}: Options): ContinueExternal {
  const { t } = useTranslation("common");
  const [confirm, setConfirm] = useState<{
    run: RunSummary;
    pid: number | null;
  } | null>(null);
  const [busy, setBusy] = useState(false);
  const [progress, setProgress] = useState<string | null>(null);

  async function attempt(run: RunSummary, takeover: boolean) {
    setBusy(true);
    setProgress(
      takeover ? t("continueExternal.closingTheExternalSession") : null
    );
    const result = await resumeRun(run, takeover);
    setBusy(false);
    setProgress(null);
    if (result === OpRes.fail) {
      return;
    }
    if (needsTakeover(result)) {
      setConfirm({ run, pid: result.pid });
      return;
    }
    onResumed(result);
  }

  const dialog = confirm ? (
    <TakeoverDialog
      pid={confirm.pid}
      returnFocus={returnFocus}
      onCancel={() => setConfirm(null)}
      onConfirm={() => {
        const { run } = confirm;
        setConfirm(null);
        void attempt(run, true);
      }}
    />
  ) : null;

  return {
    start: (run) => void attempt(run, false),
    dialog,
    busy,
    progress,
  };
}
