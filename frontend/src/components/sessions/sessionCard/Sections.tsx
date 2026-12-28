import type { RunSummary } from "@/globals/ts/types/ResInterfaces";
import type { RepoInfo } from "@/globals/ts/types/DataInterfaces";
import type { RepoChanges } from "@/hooks/useRepoChanges";
import RepoCard from "@/components/diff/repoCard/RepoCard";
import Actions from "./Actions";
import Subagents from "./Subagents";

interface SectionsProps {
  /** The open session; absent on the new-session page, where there are no subagents. */
  run?: RunSummary;
  projectRoot: string;
  repos: RepoInfo[];
  changes: Record<string, RepoChanges | undefined>;
  /** What a repo that is the project root ("." ) is called. */
  rootName: string;
  /** Open the diff modal on this repo and branch (`head` empty: the working tree). */
  onOpenDiff: (repo: string, head: string) => void;
}

/** The sections of the session card, in order: repos, subagents, the quick actions. */
export default function Sections({
  run,
  projectRoot,
  repos,
  changes,
  rootName,
  onOpenDiff,
}: SectionsProps) {
  return (
    <>
      {repos.length > 0 && (
        <section className="session-card__block">
          <RepoCard
            repos={repos}
            changes={changes}
            rootName={rootName}
            onOpenDiff={onOpenDiff}
          />
        </section>
      )}
      {run && <Subagents run={run} />}
      <section className="session-card__block session-card__block--actions">
        <Actions projectRoot={projectRoot} projectName={rootName} />
      </section>
    </>
  );
}
