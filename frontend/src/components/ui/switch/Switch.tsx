import "./Switch.scss";

interface SwitchProps {
  checked: boolean;
  onChange: (next: boolean) => void;
  /** The visible word beside the switch (also its accessible name). */
  label: string;
  disabled?: boolean;
}

/** An on/off setting that applies as a draft like every other field (nothing happens before Save). */
export default function Switch({
  checked,
  onChange,
  label,
  disabled,
}: SwitchProps) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      className="switch"
      disabled={disabled}
      onClick={() => onChange(!checked)}
    >
      <span className="switch__track" aria-hidden="true">
        <span className="switch__thumb" />
      </span>
      {label}
    </button>
  );
}
