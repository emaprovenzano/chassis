import "./ThemeChoice.scss";
import type { Theme } from "@/hooks/useTheme";

interface ThemeChoiceProps {
  value: Theme;
  onChange: (next: Theme) => void;
  label: string;
  options: ReadonlyArray<{ value: Theme; label: string }>;
}

/**
 * The theme as two cards, each with a small preview drawn in its own theme: the tokens are scoped
 * by `data-theme` on the preview, so it shows the real colours of a theme that is not the active one.
 */
export default function ThemeChoice({
  value,
  onChange,
  label,
  options,
}: ThemeChoiceProps) {
  return (
    <div className="theme-choice" role="radiogroup" aria-label={label}>
      {options.map((option) => (
        <label
          key={option.value}
          className={`theme-choice__card${value === option.value ? " is-on" : ""}`}
        >
          <span
            className="theme-choice__preview"
            data-theme={option.value}
            aria-hidden="true"
          >
            <span className="theme-choice__side" />
            <span className="theme-choice__main">
              <span className="theme-choice__bar theme-choice__bar--short" />
              <span className="theme-choice__bar" />
              <span className="theme-choice__chip" />
            </span>
          </span>
          <span className="theme-choice__name">
            <input
              type="radio"
              name="theme"
              checked={value === option.value}
              onChange={() => onChange(option.value)}
            />
            {option.label}
          </span>
        </label>
      ))}
    </div>
  );
}
