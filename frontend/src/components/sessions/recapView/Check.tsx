import { useTranslation } from "react-i18next";
import type { RunSummary } from "@/globals/ts/types/ResInterfaces";
import { isRunActive, runTitle } from "@/services/RunsService";
import type { Selection } from "./Selection";

interface CheckProps {
  run: RunSummary;
  selection: Selection;
}

export default function Check({ run, selection }: CheckProps) {
  const { t } = useTranslation("sessions");
  if (!selection.active) {
    return null;
  }
  const title = runTitle(run);
  return (
    <input
      type="checkbox"
      className="row-check"
      aria-label={t("recapView.select", { title })}
      checked={selection.checked.has(run.run_id)}
      disabled={run.pinned === true || isRunActive(run)}
      onChange={() => selection.toggle(run.run_id)}
    />
  );
}
