import { PencilSimple } from "@phosphor-icons/react";
import { useTranslation } from "react-i18next";
import type { RunSummary } from "@/globals/ts/types/ResInterfaces";
import { runTitle } from "@/services/RunsService";
import IconButton from "@/components/ui/iconButton/IconButton";
import type { RunActions } from "@/hooks/useRunActions";
import type { Selection } from "./Selection";

interface RenameButtonProps {
  run: RunSummary;
  actions: RunActions;
  selection: Selection;
}

/** The "Rename" button of a row; nothing in select mode. */
export default function RenameButton({
  run,
  actions,
  selection,
}: RenameButtonProps) {
  const { t } = useTranslation("sessions");
  if (selection.active) {
    return null;
  }
  const label = t("runRow.rename", { title: runTitle(run) });
  return (
    <IconButton
      aria-label={label}
      title={label}
      onClick={() => void actions.handle(run, "rename")}
    >
      <PencilSimple className="ic" aria-hidden="true" />
    </IconButton>
  );
}
