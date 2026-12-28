import "./ActivityLine.scss";
import type { Activity } from "@/utils/ActivityUtils";

/** Animated "Thinking… / Running Tool…" line at the end of a live thread. */
export default function ActivityLine({ activity }: { activity: Activity }) {
  return (
    <div className="activity-line" role="status" data-kind={activity.kind}>
      <span className="activity__dots" aria-hidden="true">
        <i />
        <i />
        <i />
      </span>
      <span>{activity.label}</span>
    </div>
  );
}
