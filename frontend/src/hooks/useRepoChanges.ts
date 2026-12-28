import { useEffect, useState } from "react";
import { fetchDiff } from "@/services/FilesService";
import type { RepoInfo } from "@/globals/ts/types/DataInterfaces";

export interface RepoChanges {
  added: number;
  deleted: number;
}

/** What the diff of a repo shows: its branch against the default one, or the working tree when it is on it. */
export function diffHead(repo: RepoInfo): string {
  return repo.branch === repo.default_branch ? "" : repo.branch;
}

/**
 * The changes of every repo vs its default branch (+added −deleted, from the same diff the modal shows), read
 * again when a repo's branch or state changes. A repo whose diff cannot be read has no entry.
 */
export function useRepoChanges(
  repos: RepoInfo[]
): Record<string, RepoChanges | undefined> {
  const [changes, setChanges] = useState<
    Record<string, RepoChanges | undefined>
  >({});
  const key = repos
    .map(
      (repo) =>
        `${repo.path}|${repo.branch}|${repo.default_branch}|${repo.dirty}|${repo.ahead}|${repo.empty ? 1 : 0}`
    )
    .join("\n");

  useEffect(() => {
    let active = true;
    for (const repo of repos) {
      // A repo with no commit yet has nothing to compare: the card says so.
      if (repo.empty) {
        continue;
      }
      fetchDiff(repo.path, repo.default_branch, diffHead(repo)).then(
        (diff) =>
          active &&
          setChanges((current) => ({
            ...current,
            [repo.path]: {
              added: diff.files.reduce(
                (sum, file) => sum + (file.added ?? 0),
                0
              ),
              deleted: diff.files.reduce(
                (sum, file) => sum + (file.deleted ?? 0),
                0
              ),
            },
          })),
        () =>
          active &&
          setChanges((current) => ({ ...current, [repo.path]: undefined }))
      );
    }
    return () => {
      active = false;
    };
    // `key` stands for the repos: they are read again only when one of them changed.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);

  return changes;
}
