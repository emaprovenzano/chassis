import { useEffect, useState } from "react";
import { fetchSync } from "@/services/MemoryService";
import type { SyncOverview } from "@/globals/ts/types/ResInterfaces";
import { currentProjectId } from "@/services/RouteService";
import {
  dismissNoRemote,
  noRemoteDismissed,
  storesWithoutRemote,
} from "@/utils/NoRemoteUtils";
import LocalOnlyLine from "@/components/memory/localOnlyLine/LocalOnlyLine";

/** The project's home reminds, once a week, that a memory has no remote. */
export default function NoRemoteBanner({
  onAddRemote,
}: {
  onAddRemote?: () => void;
}) {
  const [overview, setOverview] = useState<SyncOverview | null>(null);
  const [, setShown] = useState(0);
  const projectId = currentProjectId();
  useEffect(() => {
    let active = true;
    fetchSync().then(
      (data) => active && setOverview(data),
      () => active && setOverview(null)
    );
    return () => {
      active = false;
    };
  }, []);
  if (!overview) return null;
  const hidden = storesWithoutRemote(overview, projectId)
    .filter((store) => noRemoteDismissed(store.key))
    .map((store) => store.key);
  return (
    <div className="no-remote-home">
      <LocalOnlyLine
        overview={overview}
        projectId={projectId}
        hiddenKeys={hidden}
        onAddRemote={onAddRemote}
        onClose={(keys) => {
          keys.forEach((key) => dismissNoRemote(key));
          setShown((value) => value + 1);
        }}
      />
    </div>
  );
}
