import type { RunSummary } from "@/globals/ts/types/ResInterfaces";
import type { PaletteSource } from "@/utils/PaletteUtils";
import { displayStatus } from "./RunsService";
import i18n from "@/libs/lang/i18n";

/** The built-in "Runs" source: task, title, model, connection and ``now``. */
export function buildRunSource(runs: RunSummary[]): PaletteSource {
  return {
    id: "runs",
    label: i18n.t("sessions:sessionsPanel.runs"),
    items: runs.map((run) => ({
      id: run.run_id,
      title: run.task || run.run_id,
      subtitle: run.now ?? run.title ?? run.model,
      status: displayStatus(run),
      runId: run.run_id,
      recentKey: `run:${run.run_id}`,
      searchText: [
        run.task,
        run.title ?? "",
        run.model,
        run.connection,
        run.now ?? "",
        run.run_id,
      ].join(" "),
    })),
  };
}
