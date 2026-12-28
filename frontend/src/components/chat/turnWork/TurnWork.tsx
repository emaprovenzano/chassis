import "./TurnWork.scss";
import { useState, type ReactNode } from "react";
import { CaretRight } from "@phosphor-icons/react";
import { useTranslation } from "react-i18next";
import { formatElapsed } from "@/services/RunsService";

interface TurnWorkProps {
  /** The turn has ended: the row is closed until the user opens it. */
  finished: boolean;
  /** Seconds from the first event of the turn; null when the events carry no timestamps. */
  durationS: number | null;
  /** Tool calls of the turn. */
  tools: number;
  /** The work itself: tools, thoughts and intermediate answers. */
  children: ReactNode;
}

/** "Worked for 2m 14s · 9 tools": the work behind an answer, one line that opens on request. */
export default function TurnWork({
  finished,
  durationS,
  tools,
  children,
}: TurnWorkProps) {
  const { t } = useTranslation("chat");
  // The user's own toggle wins; until then the row follows the turn (open while it runs).
  const [toggled, setToggled] = useState<boolean | null>(null);
  const open = toggled ?? !finished;
  const duration = durationS === null ? null : formatElapsed(durationS);
  const label = finished
    ? duration
      ? t("turnWork.worked", { duration, count: tools })
      : t("turnWork.workedNoTime", { count: tools })
    : duration
      ? t("turnWork.working", { duration })
      : t("turnWork.workingNoTime");

  return (
    <div className="turn-work">
      <button
        type="button"
        className="turn-work__head"
        aria-expanded={open}
        onClick={() => setToggled(!open)}
      >
        <CaretRight className="ic turn-work__chev" aria-hidden="true" />
        {label}
      </button>
      {open && <div className="turn-work__log">{children}</div>}
    </div>
  );
}
