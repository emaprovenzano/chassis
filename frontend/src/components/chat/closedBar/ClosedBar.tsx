import "./ClosedBar.scss";
import { useState } from "react";
import type { RunSummary } from "@/globals/ts/types/ResInterfaces";
import { needsTakeover } from "@/services/RunsExternalService";
import { reopenSession } from "@/services/SessionsService";
import { OpRes } from "@/utils/enums/ActionOps";
import TakeoverDialog from "@/components/sessions/takeoverDialog/TakeoverDialog";
import { useTranslation } from "react-i18next";
import Button from "@/components/ui/button/Button";

interface ClosedBarProps {
  sessionId: string;
  onReopened: (run: RunSummary) => void;
  /** Not closed, but without an engine (after a restart): resume it from here, explicitly. */
  inactive?: boolean;
  /** The server stopped in the middle of a turn of this session. */
  interrupted?: boolean;
}

/** Replaces the composer on a closed session; reopening may need a take-over. */
export default function ClosedBar({
  sessionId,
  onReopened,
  inactive = false,
  interrupted = false,
}: ClosedBarProps) {
  const { t } = useTranslation("chat");
  const [busy, setBusy] = useState(false);
  const [confirm, setConfirm] = useState<{ pid: number | null } | null>(null);

  async function reopen(takeover: boolean) {
    setBusy(true);
    const result = await reopenSession(sessionId, takeover);
    setBusy(false);
    if (result === OpRes.fail) {
      return;
    }
    if (needsTakeover(result)) {
      setConfirm({ pid: result.pid });
      return;
    }
    onReopened(result);
  }

  return (
    <div className="comp">
      <div className="closed-bar" role="status">
        <span>
          {inactive
            ? t("closedBar.sessionNotActive")
            : t("closedBar.sessionClosed")}
        </span>
        {inactive && interrupted && (
          <span>{t("closedBar.itWasInterruptedDuring")}</span>
        )}
        <Button
          variant="primary"
          disabled={busy}
          onClick={() => void reopen(false)}
        >
          {inactive
            ? busy
              ? t("closedBar.resuming")
              : t("closedBar.resumeFromHere")
            : busy
              ? t("closedBar.reopening")
              : t("closedBar.reopen")}
        </Button>
      </div>
      {confirm && (
        <TakeoverDialog
          pid={confirm.pid}
          onCancel={() => setConfirm(null)}
          onConfirm={() => {
            setConfirm(null);
            void reopen(true);
          }}
        />
      )}
    </div>
  );
}
