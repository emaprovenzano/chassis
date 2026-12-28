import { useTranslation } from "react-i18next";
import type { RunSummary } from "@/globals/ts/types/ResInterfaces";
import { runTitle } from "@/services/RunsService";
import RenameInput from "@/components/sessions/renameInput/RenameInput";
import type { RunActions } from "@/hooks/useRunActions";

interface RowRenameProps {
  run: RunSummary;
  actions: RunActions;
}

/** The title editor of a row being renamed. */
export default function RowRename({ run, actions }: RowRenameProps) {
  const { t } = useTranslation("sessions");
  return (
    <RenameInput
      label={t("runRow.rename", { title: runTitle(run) })}
      value={actions.renameValue}
      onChange={actions.setRenameValue}
      onCommit={() => void actions.commitRename(run)}
      onCancel={actions.cancelRename}
    />
  );
}
