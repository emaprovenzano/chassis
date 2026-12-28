import "./StepProgress.scss";

interface StepProgressProps {
  /** The step in front, from 1. */
  current: number;
  total: number;
  /** "Step 2 of 5": the accessible name of the bar. */
  label: string;
}

/** One segment per step of a wizard: the ones reached are filled with the accent. */
export default function StepProgress({
  current,
  total,
  label,
}: StepProgressProps) {
  return (
    <div
      className="step-progress"
      role="progressbar"
      aria-label={label}
      aria-valuemin={1}
      aria-valuemax={total}
      aria-valuenow={current}
    >
      {Array.from({ length: total }, (_, index) => (
        <span
          key={index}
          className={`step-progress__seg${index < current ? " is-on" : ""}`}
        />
      ))}
    </div>
  );
}
