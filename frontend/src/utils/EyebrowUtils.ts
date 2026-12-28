import type { RepoInfo } from "@/globals/ts/types/DataInterfaces";
import i18n from "@/libs/lang/i18n";

/**
 * Branch worth showing on the home: the common branch when all repos agree,
 * else the one that is off its default branch (active work), else the first.
 */
export function homeBranch(repos: RepoInfo[]): string | null {
  if (repos.length === 0) {
    return null;
  }
  const branches = new Set(repos.map((repo) => repo.branch));
  if (branches.size === 1) {
    return repos[0].branch;
  }
  return (
    repos.find((repo) => repo.branch !== "main" && repo.branch !== "master")
      ?.branch ?? repos[0].branch
  );
}

/** ``chassis · main · 2 sessions need you``; the last part only when something waits. */
export function eyebrowParts(
  project: string,
  branch: string | null,
  needsYou: number
): string[] {
  const parts = [project];
  if (branch) {
    parts.push(branch);
  }
  if (needsYou > 0) {
    parts.push(
      needsYou === 1
        ? i18n.t("sessions:eyebrow.1SessionNeedsYou")
        : i18n.t("sessions:eyebrow.sessionsNeedYou", { n: needsYou })
    );
  }
  return parts;
}
