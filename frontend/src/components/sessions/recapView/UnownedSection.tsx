import type { RunSummary } from "@/globals/ts/types/ResInterfaces";
import SectionLabel from "@/components/ui/sectionLabel/SectionLabel";
import type { RunActions } from "@/hooks/useRunActions";
import Pager from "./Pager";
import type { Selection } from "./Selection";
import SubShellRow from "./SubShellRow";
import type { usePaged } from "./usePaged";

interface UnownedSectionProps {
  label: string;
  paged: ReturnType<typeof usePaged<RunSummary>>;
  onOpen: (runId: string) => void;
  selection: Selection;
  actions: RunActions;
}

/** A paginated section of runs that have no orchestrator; nothing when it is empty. */
export default function UnownedSection({
  label,
  paged,
  onOpen,
  selection,
  actions,
}: UnownedSectionProps) {
  if (paged.pages === 1 && paged.items.length === 0) {
    return null;
  }
  return (
    <>
      <SectionLabel>
        <span>{label}</span>
      </SectionLabel>
      <ul className="recap-subs">
        {paged.items.map((run) => (
          <SubShellRow
            key={run.run_id}
            run={run}
            onOpen={onOpen}
            selection={selection}
            actions={actions}
          />
        ))}
      </ul>
      <Pager
        current={paged.current}
        pages={paged.pages}
        onPage={paged.setPage}
      />
    </>
  );
}
