import "./Spinner.scss";

interface SpinnerProps {
  /** What is running; it is the accessible name. */
  label: string;
}

/** A small inline spinner for a button's work in progress; it stands still for reduced motion. */
export default function Spinner({ label }: SpinnerProps) {
  return <span className="spinner" role="progressbar" aria-label={label} />;
}
