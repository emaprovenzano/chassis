import "./FilesPanel.scss";
import {
  ArrowsClockwise,
  CaretDown,
  CaretRight,
  File,
  Folder,
  GitBranch,
} from "@phosphor-icons/react";
import type { FileTree } from "@/hooks/useFileTree";
import { repoFor, visibleRows } from "@/utils/TreeUtils";
import { useTranslation } from "react-i18next";
import Badge from "@/components/ui/badge/Badge";
import EmptyState from "@/components/ui/emptyState/EmptyState";
import Button from "@/components/ui/button/Button";
import StatusText from "@/components/ui/statusText/StatusText";
import PanelList from "@/components/ui/panelList/PanelList";
import Panel from "@/components/ui/panel/Panel";
import RowHint from "@/components/ui/rowHint/RowHint";

interface FilesPanelProps {
  tree: FileTree;
  selectedPath: string | null;
  onOpenFile: (path: string) => void;
}

export default function FilesPanel({
  tree,
  selectedPath,
  onOpenFile,
}: FilesPanelProps) {
  const { t } = useTranslation("files");
  const rows = visibleRows(tree.state);

  return (
    <Panel aria-label={t("common:general.files")}>
      <div className="new-session">
        <Button
          aria-label={t("filesPanel.refreshFiles")}
          title={t("filesPanel.refreshFiles")}
          disabled={tree.reloading}
          onClick={() => void tree.reload()}
        >
          <ArrowsClockwise className="ic" aria-hidden="true" />
          {tree.reloading
            ? t("filesPanel.refreshing")
            : t("common:general.refresh")}
        </Button>
      </div>
      {tree.error && (
        <StatusText variant="panel-error">{tree.error}</StatusText>
      )}
      {!tree.error && rows.length === 0 && (
        <EmptyState tone="loading">{t("filesPanel.loadingFiles")}</EmptyState>
      )}
      <PanelList role="tree" aria-label={t("filesPanel.projectFiles")}>
        {rows.map(({ entry, depth, open, loading }) => {
          const isDir = entry.type === "dir";
          const repo = isDir ? repoFor(entry, tree.repos) : undefined;
          const selected = !isDir && entry.path === selectedPath;
          return (
            <button
              key={entry.path}
              type="button"
              role="treeitem"
              aria-level={depth + 1}
              aria-expanded={isDir ? open : undefined}
              aria-selected={selected}
              className={`frow${selected ? " sel" : ""}`}
              style={{
                paddingLeft: `calc(var(--sp-3) + ${depth} * var(--sp-5))`,
              }}
              onClick={() =>
                isDir ? tree.toggle(entry.path) : onOpenFile(entry.path)
              }
            >
              {isDir ? (
                open ? (
                  <CaretDown className="ic" aria-hidden="true" />
                ) : (
                  <CaretRight className="ic" aria-hidden="true" />
                )
              ) : (
                <span className="ic" aria-hidden="true" />
              )}
              {isDir ? (
                <Folder className="ic" aria-hidden="true" />
              ) : (
                <File className="ic" aria-hidden="true" />
              )}
              <span className="frow-name mono">{entry.name}</span>
              {repo && (
                <Badge
                  variant="accent"
                  mono
                  title={t("filesPanel.branch", { name: repo.branch })}
                >
                  <GitBranch className="ic" aria-hidden="true" />
                  {repo.branch}
                </Badge>
              )}
              {repo?.dirty && (
                <span
                  className="dirty-dot"
                  title={t("filesPanel.uncommittedChanges")}
                  role="img"
                  aria-label={t("filesPanel.dirty")}
                />
              )}
              {loading && <RowHint>…</RowHint>}
            </button>
          );
        })}
      </PanelList>
    </Panel>
  );
}
