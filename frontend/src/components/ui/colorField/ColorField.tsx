import "./ColorField.scss";
import { useTranslation } from "react-i18next";
import { isHexColor } from "@/utils/ColorUtils";
import StatusText from "@/components/ui/statusText/StatusText";

export interface ColorFieldProps {
  /** The colour, `#rrggbb`; an unfinished hex keeps the swatch on `fallback`. */
  value: string;
  onChange: (next: string) => void;
  /** Accessible name of the row (the swatch and the text field both use it). */
  label: string;
  /** The colour shown in the swatch while *value* is not a valid hex yet. */
  fallback?: string;
}

/**
 * A colour on one line: the native swatch and an editable, validated hex field side
 * by side. One component for the project badge colour and the connection badge colour, so the two
 * look and behave the same; the caller keeps the draft and decides when it is saved.
 */
export default function ColorField({
  value,
  onChange,
  label,
  fallback,
}: ColorFieldProps) {
  const { t } = useTranslation("common");
  const valid = isHexColor(value);
  return (
    <span className="settings-hex-row">
      <input
        type="color"
        className="settings-color"
        aria-label={label}
        value={valid ? value : (fallback ?? "#8f94ab")}
        onChange={(event) => onChange(event.target.value)}
      />
      <input
        className="padd__input mono settings-hex"
        aria-label={t("colorField.hex", { label })}
        spellCheck={false}
        autoComplete="off"
        value={value}
        onChange={(event) => onChange(event.target.value.trim())}
      />
      {!valid && (
        <StatusText variant="form-error" as="span" role="alert">
          {t("general.aColourIsRrggbb")}
        </StatusText>
      )}
    </span>
  );
}
