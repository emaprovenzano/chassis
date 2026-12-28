import "./RepoCard.scss";
import { Eye, GitBranch } from "@phosphor-icons/react";
import { useTranslation } from "react-i18next";
import type { RepoInfo } from "@/globals/ts/types/DataInterfaces";
import { diffHead, type RepoChanges } from "@/hooks/useRepoChanges";

interface RepoCardProps {
  repos: RepoInfo[];
  changes: Record<string, RepoChanges | undefined>;
  /** What a repo that is the project root ("." ) is called. */
  rootName: string;
  /** Open the diff modal on this repo and branch (`head` empty: the working tree). */
  onOpenDiff: (repo: string, head: string) => void;
}

/**
 * The repos of the project, the section of the session card: each one's branch and its changes vs
 * its default branch, a click opens the diff. Read only (no commit, push or PR).
 */
export default function RepoCard({
  repos,
  changes,
  rootName,
  onOpenDiff,
}: RepoCardProps) {
  const { t } = useTranslation("diff");
  if (repos.length === 0) {
    return null;
  }
  return (
    <div className="repo-card__repos">
      {repos.map((repo) => {
        const found = changes[repo.path];
        const clean = found !== undefined && !found.added && !found.deleted;
        return (
          <div key={repo.path} className="repo-card__repo">
            <div className="repo-card__row">
              <GitBranch className="ic" aria-hidden="true" />
              <b title={repo.path === "." && rootName ? rootName : repo.path}>
                {repo.path === "." && rootName ? rootName : repo.path}
              </b>
              <span
                className="repo-card__num mono"
                title={
                  repo.empty
                    ? `${repo.branch} · ${t("repoCard.noCommits")}`
                    : repo.branch
                }
              >
                {repo.empty
                  ? `${repo.branch} · ${t("repoCard.noCommits")}`
                  : repo.branch}
              </span>
            </div>
            {repo.empty ? null : clean ? (
              <div className="repo-card__row repo-card__row--clean">
                {t("repoCard.clean")}
              </div>
            ) : (
              <button
                type="button"
                className="repo-card__row repo-card__changes"
                onClick={() => onOpenDiff(repo.path, diffHead(repo))}
              >
                <Eye className="ic" aria-hidden="true" />
                {t("repoCard.changesVs", { base: repo.default_branch })}
                {found && (
                  <span className="repo-card__num mono">
                    <span className="add">+{found.added}</span>{" "}
                    <span className="del">−{found.deleted}</span>
                  </span>
                )}
              </button>
            )}
          </div>
        );
      })}
    </div>
  );
}
