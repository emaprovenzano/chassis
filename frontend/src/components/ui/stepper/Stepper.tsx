import "./Stepper.scss";
import { Minus, Plus } from "@phosphor-icons/react";
import { clamp } from "@/utils/NumberUtils";

interface StepperProps {
  value: number;
  onChange: (next: number) => void;
  min: number;
  max: number;
  /** Accessible name of the number. */
  label: string;
  decreaseLabel: string;
  increaseLabel: string;
}

/** A whole number with − and + around it; the field accepts typing, the buttons stop at the limits. */
export default function Stepper({
  value,
  onChange,
  min,
  max,
  label,
  decreaseLabel,
  increaseLabel,
}: StepperProps) {
  return (
    <div className="stepper">
      <button
        type="button"
        className="stepper__btn"
        aria-label={decreaseLabel}
        disabled={value <= min}
        onClick={() => onChange(clamp(value - 1, min, max))}
      >
        <Minus className="ic" aria-hidden="true" />
      </button>
      <input
        type="number"
        className="stepper__input"
        min={min}
        max={max}
        aria-label={label}
        value={value}
        onChange={(event) => onChange(Number(event.target.value))}
      />
      <button
        type="button"
        className="stepper__btn"
        aria-label={increaseLabel}
        disabled={value >= max}
        onClick={() => onChange(clamp(value + 1, min, max))}
      >
        <Plus className="ic" aria-hidden="true" />
      </button>
    </div>
  );
}
