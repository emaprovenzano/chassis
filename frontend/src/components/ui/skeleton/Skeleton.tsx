import "./Skeleton.scss";

interface SkeletonProps {
  /** What is on its way, for screen readers ("Loading runs…"). */
  label: string;
  rows?: number;
  className?: string;
}

/** A list or pane on its way: quiet rows that pulse, shown until the data has arrived (never the empty state). */
export default function Skeleton({
  label,
  rows = 4,
  className,
}: SkeletonProps) {
  return (
    <div
      className={`skeleton${className ? ` ${className}` : ""}`}
      role="status"
      aria-label={label}
    >
      {Array.from({ length: rows }, (_, index) => (
        <span key={index} className="skeleton__row" aria-hidden="true" />
      ))}
    </div>
  );
}
