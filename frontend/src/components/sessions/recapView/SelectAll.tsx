import { useEffect, useRef } from "react";
import { useTranslation } from "react-i18next";

interface SelectAllProps {
  ids: string[];
  checked: ReadonlySet<string>;
  onChange: (next: ReadonlySet<string>) => void;
}

/** The "Select all" checkbox of the recap toolbar: checks every selectable row. */
export default function SelectAll({ ids, checked, onChange }: SelectAllProps) {
  const { t } = useTranslation("sessions");
  const ref = useRef<HTMLInputElement>(null);
  const all = ids.length > 0 && ids.every((id) => checked.has(id));
  const some = ids.some((id) => checked.has(id));

  useEffect(() => {
    if (ref.current) {
      ref.current.indeterminate = some && !all;
    }
  }, [some, all]);

  function toggle() {
    const next = new Set(checked);
    if (all) {
      for (const id of ids) {
        next.delete(id);
      }
    } else {
      for (const id of ids) {
        next.add(id);
      }
    }
    onChange(next);
  }

  return (
    <label className="recap-select-all">
      <input
        ref={ref}
        type="checkbox"
        className="row-check"
        checked={all}
        disabled={ids.length === 0}
        onChange={toggle}
      />
      {t("recapView.selectAll")}
    </label>
  );
}
