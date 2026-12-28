import type { DisplayStatus } from "@/globals/ts/types/DataInterfaces";
import Badge from "@/components/ui/badge/Badge";
import { useTranslation } from "react-i18next";

const LABELS: Record<DisplayStatus, string> = {
  running: "common:general.running2",
  waiting: "sessions:statusPill.waitingApproval",
  idle: "sessions:statusPill.idle",
  done: "sessions:statusPill.done",
  error: "sessions:statusPill.error",
  lost: "sessions:statusPill.lost",
};

interface StatusPillProps {
  status: DisplayStatus;
  /** Collapse the status to open or closed: only an open session that is running gets a mark. */
  lifecycle?: boolean;
  /** Lifecycle override for runs whose activity is not their status alone (idle externals). */
  active?: boolean;
  /** The turn ended and the user answers next. */
  awaiting?: boolean;
}

const OPEN: ReadonlySet<DisplayStatus> = new Set([
  "running",
  "waiting",
  "idle",
]);

/**
 * The status mark of a session: only "your turn", "running", "waiting approval" and "error" get one.
 * Idle, done and closed are neutral and say nothing.
 */
export default function StatusPill({
  status,
  lifecycle = false,
  active,
  awaiting = false,
}: StatusPillProps) {
  const { t } = useTranslation("sessions");
  if (awaiting) {
    return (
      <Badge variant="attention" dot="attention" pulse>
        {t("statusPill.yourTurn")}
      </Badge>
    );
  }
  if (lifecycle && !(active ?? OPEN.has(status))) {
    return null;
  }
  switch (status) {
    case "running":
      return (
        <Badge variant="info" dot="info" pulse>
          {t(LABELS.running)}
        </Badge>
      );
    case "waiting":
      return (
        <Badge variant="attention" dot="attention" pulse>
          {t(LABELS.waiting)}
        </Badge>
      );
    case "error":
    case "lost":
      return <Badge variant="danger">{t(LABELS[status])}</Badge>;
    default:
      return null;
  }
}
