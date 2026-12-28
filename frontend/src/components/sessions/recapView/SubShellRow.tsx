import type { RunSummary } from "@/globals/ts/types/ResInterfaces";
import ProviderBadge from "@/components/sessions/providerBadge/ProviderBadge";
import StatusPill from "@/components/sessions/statusPill/StatusPill";
import { displayStatus, formatClock, runTitle } from "@/services/RunsService";
import type { RunActions } from "@/hooks/useRunActions";
import Check from "./Check";
import RenameButton from "./RenameButton";
import RowRename from "./RowRename";
import type { Selection } from "./Selection";

interface SubShellRowProps {
  run: RunSummary;
  onOpen: (runId: string) => void;
  selection: Selection;
  actions: RunActions;
}

export default function SubShellRow({
  run,
  onOpen,
  selection,
  actions,
}: SubShellRowProps) {
  return (
    <li className="recap-sub-row">
      <Check run={run} selection={selection} />
      {actions.renamingId === run.run_id ? (
        <RowRename run={run} actions={actions} />
      ) : (
        <>
          <button
            type="button"
            className="recap-sub"
            onClick={() => onOpen(run.run_id)}
          >
            <span className="recap-title">{runTitle(run)}</span>
            <StatusPill status={displayStatus(run)} />
            <ProviderBadge
              connection={run.connection}
              harness={run.harness}
              model={run.model}
            />
            <span className="recap-elapsed">{formatClock(run.elapsed_s)}</span>
          </button>
          <RenameButton run={run} actions={actions} selection={selection} />
        </>
      )}
    </li>
  );
}
