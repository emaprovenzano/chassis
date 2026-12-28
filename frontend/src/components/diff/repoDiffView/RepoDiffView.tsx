import "./RepoDiffView.scss";
import { useEffect, useState } from "react";
import { fetchBranches, fetchDiff, fetchRepos } from "@/services/FilesService";
import type { RepoInfo } from "@/globals/ts/types/DataInterfaces";
import type {
  BranchesResponse,
  DiffResponse,
} from "@/globals/ts/types/ResInterfaces";
import { parseDiff } from "@/utils/ParseUtils";
import Modal from "@/components/ui/modal/Modal";
import ModalHeader from "@/components/ui/modalHeader/ModalHeader";
import Select from "@/components/ui/select/Select";
import { useTranslation } from "react-i18next";
import Banner from "@/components/ui/banner/Banner";
import EmptyState from "@/components/ui/emptyState/EmptyState";
import CodeLines from "@/components/ui/codeLines/CodeLines";
import StatusText from "@/components/ui/statusText/StatusText";
import i18n from "@/libs/lang/i18n";
import { errorText } from "@/services/ApiErrorService";

interface RepoDiffViewProps {
  /** Repo and branch to open on, e.g. from a worker run. */
  repo?: string;
  head?: string;
  /** What a repo that is the project root ("." ) is called, as in the repo card. */
  rootName?: string;
  onClose: () => void;
}

/** The diff modal: working tree against HEAD, or ``base...branch`` for a repo. Read only. */
export default function RepoDiffView({
  repo: initialRepo,
  head: initialHead,
  rootName = "",
  onClose,
}: RepoDiffViewProps) {
  const { t } = useTranslation("diff");
  const [repos, setRepos] = useState<RepoInfo[] | null>(null);
  const [repo, setRepo] = useState(initialRepo ?? "");
  const [branches, setBranches] = useState<BranchesResponse | null>(null);
  const [head, setHead] = useState(initialHead ?? "");
  // Empty: the repo's default branch, which the server finds.
  const [base, setBase] = useState("");
  const [result, setResult] = useState<{
    key: string;
    diff: DiffResponse | null;
    error: string | null;
  } | null>(null);

  useEffect(() => {
    function handleKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape") {
        onClose();
      }
    }
    document.addEventListener("keydown", handleKeyDown);
    return () => document.removeEventListener("keydown", handleKeyDown);
  }, [onClose]);

  useEffect(() => {
    let active = true;
    fetchRepos().then(
      (found) => {
        if (active) {
          setRepos(found);
          setRepo((current) => current || found[0]?.path || "");
        }
      },
      (cause) =>
        active &&
        setResult({
          key: "",
          diff: null,
          error: errorText(cause, i18n.t("diff:repoDiffView.failedToLoadThe")),
        })
    );
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    if (!repo) {
      return;
    }
    let active = true;
    fetchBranches(repo).then(
      (found) => active && setBranches(found),
      () => active && setBranches(null)
    );
    return () => {
      active = false;
    };
  }, [repo]);

  const key = `${repo}|${base}|${head}`;
  useEffect(() => {
    if (!repo) {
      return;
    }
    let active = true;
    fetchDiff(repo, base, head).then(
      (diff) => active && setResult({ key, diff, error: null }),
      (cause) =>
        active &&
        setResult({
          key,
          diff: null,
          error: errorText(cause, i18n.t("diff:repoDiffView.failedToLoadThe")),
        })
    );
    return () => {
      active = false;
    };
  }, [repo, base, head, key]);

  const current =
    result && (result.key === key || result.key === "") ? result : null;
  const diff = current?.diff ?? null;
  const files = diff ? parseDiff(diff.diff) : [];
  const [picked, setPicked] = useState<string | null>(null);
  const file = files.find((item) => item.path === picked) ?? files[0];
  const totals = {
    added: diff?.files.reduce((sum, item) => sum + (item.added ?? 0), 0) ?? 0,
    deleted:
      diff?.files.reduce((sum, item) => sum + (item.deleted ?? 0), 0) ?? 0,
  };
  const names = branches?.branches ?? [];
  const shownBase =
    base || repos?.find((item) => item.path === repo)?.default_branch || "";
  const repoName = (path: string) =>
    path === "." && rootName ? rootName : path;

  return (
    <Modal
      variant="action"
      className="diff-modal"
      onClose={onClose}
      aria-label={t("repoDiffView.diff")}
    >
      <ModalHeader title={t("repoDiffView.diff")} onClose={onClose} />
      <div className="modal__body diff-view">
        <div className="diff-controls">
          <Select
            label={t("repoDiffView.repository")}
            mono
            value={repo}
            options={[
              ...(repos ?? []).map((item) => ({
                value: item.path,
                label: `${repoName(item.path)}${item.dirty ? " •" : ""}`,
              })),
              ...(repo && !(repos ?? []).some((item) => item.path === repo)
                ? [{ value: repo, label: repoName(repo) }]
                : []),
            ]}
            onChange={(next) => {
              setRepo(next);
              setHead("");
              setBase("");
              setBranches(null);
            }}
          />
          <Select
            label={t("repoDiffView.compare")}
            mono
            value={head}
            options={[
              { value: "", label: t("repoDiffView.workingTree") },
              ...(head && !names.includes(head)
                ? [{ value: head, label: head }]
                : []),
              ...names.map((name) => ({ value: name, label: name })),
            ]}
            onChange={setHead}
          />
          {head && (
            <Select
              label={t("repoDiffView.base")}
              mono
              value={shownBase}
              options={[
                ...(shownBase && !names.includes(shownBase)
                  ? [{ value: shownBase, label: shownBase }]
                  : []),
                ...names.map((name) => ({ value: name, label: name })),
              ]}
              onChange={setBase}
            />
          )}
        </div>
        {!current && repo && (
          <EmptyState tone="loading">
            {t("repoDiffView.loadingDiff")}
          </EmptyState>
        )}
        {repos !== null && repos.length === 0 && (
          <EmptyState>{t("repoDiffView.noGitRepositoriesFound")}</EmptyState>
        )}
        {current?.error && (
          <StatusText variant="panel-error">{current.error}</StatusText>
        )}
        {diff && files.length === 0 && (
          <EmptyState>
            {head
              ? t("repoDiffView.noChangesBetween", { base: diff.base, head })
              : t("repoDiffView.workingTreeIsClean")}
          </EmptyState>
        )}
        {diff && files.length > 0 && (
          <>
            <p className="diff-summary">
              {diff.files.length} {diff.files.length === 1 ? "file" : "files"} ·{" "}
              <span className="add">+{totals.added}</span>{" "}
              <span className="del">−{totals.deleted}</span>
            </p>
            {diff.truncated && (
              <Banner variant="warn" className="viewer-notice">
                {t("repoDiffView.diffTruncatedShowingThe")}
              </Banner>
            )}
            <div className="diff-split">
              <ul className="diff-files" aria-label={t("repoDiffView.files")}>
                {files.map((item) => {
                  const stat = diff.files.find(
                    (entry) => entry.path === item.path
                  );
                  return (
                    <li key={item.path}>
                      <button
                        type="button"
                        className="diff-files__item"
                        aria-current={
                          item.path === file?.path ? "true" : undefined
                        }
                        title={item.path}
                        onClick={() => setPicked(item.path)}
                      >
                        <span className="diff-files__path mono">
                          {item.path}
                        </span>
                        <span className="diff-files__num mono">
                          <span className="add">+{stat?.added ?? 0}</span>{" "}
                          <span className="del">−{stat?.deleted ?? 0}</span>
                        </span>
                      </button>
                    </li>
                  );
                })}
              </ul>
              {file && (
                <CodeLines
                  className="diff-code"
                  aria-label={t("repoDiffView.diffOf", { path: file.path })}
                >
                  {file.lines.map((line, index) => (
                    <div key={index} className={`ln diff-${line.kind}`}>
                      <span aria-hidden="true">
                        {line.kind === "add"
                          ? "+"
                          : line.kind === "del"
                            ? "−"
                            : ""}
                      </span>
                      <span>{line.text || " "}</span>
                    </div>
                  ))}
                </CodeLines>
              )}
            </div>
          </>
        )}
      </div>
    </Modal>
  );
}
