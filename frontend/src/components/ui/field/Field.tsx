import type { ReactNode } from "react";
import "./Field.scss";

interface FieldProps {
  /** The name of the field, on the left (a phone stacks it above the control). */
  label: ReactNode;
  /** Extra classes of the label (a numbered step). */
  labelClassName?: string;
  /** The control sits inside the label element, so the label names it for assistive tech. */
  wrap?: boolean;
  /** Label above the control at every width (a long control: a key, a list). */
  stack?: boolean;
  hint?: ReactNode;
  error?: ReactNode;
  children: ReactNode;
}

/** One field of a form: label, control, then a hint and an error. One look for text, number and select. */
export default function Field({
  label,
  labelClassName,
  wrap = false,
  stack = false,
  hint,
  error,
  children,
}: FieldProps) {
  const body = (
    <>
      <span
        className={`field__label${labelClassName ? ` ${labelClassName}` : ""}`}
      >
        {label}
      </span>
      <div className="field__control">{children}</div>
      {hint && <div className="field__hint">{hint}</div>}
      {error && (
        <span className="field__error" role="alert">
          {error}
        </span>
      )}
    </>
  );
  const className = `field${stack ? " field--stack" : ""}`;
  return wrap ? (
    <label className={className}>{body}</label>
  ) : (
    <div className={className}>{body}</div>
  );
}
