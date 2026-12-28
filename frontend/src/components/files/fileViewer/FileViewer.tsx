import "./FileViewer.scss";
import { useEffect, useState } from "react";
import { createPortal } from "react-dom";
import {
  FILE_CONFLICT,
  fetchFileContent,
  saveFileContent,
} from "@/services/FilesService";
import { OpRes } from "@/utils/enums/ActionOps";
import type { FileContent } from "@/globals/ts/types/ResInterfaces";
import { formatMtime, formatSize, repoOfFile } from "@/utils/TreeUtils";
import { useRepos } from "@/contexts/ReposContext";
import { useTranslation } from "react-i18next";
import i18n from "@/libs/lang/i18n";
import Badge from "@/components/ui/badge/Badge";
import Banner from "@/components/ui/banner/Banner";
import EmptyState from "@/components/ui/emptyState/EmptyState";
import Button from "@/components/ui/button/Button";
import CodeLines from "@/components/ui/codeLines/CodeLines";
import StatusText from "@/components/ui/statusText/StatusText";
import ViewerHead from "@/components/ui/viewerHead/ViewerHead";

interface Loaded {
  path: string;
  content: FileContent | null;
  error: string | null;
}

function lineCount(text: string): number {
  return text === "" ? 0 : text.replace(/\n$/, "").split("\n").length;
}

interface FileViewerProps {
  path: string;
  /** Where the Edit button goes: the side panel's header, which also shows the path. */
  actions: HTMLElement | null;
}

export default function FileViewer({ path, actions }: FileViewerProps) {
  const { t } = useTranslation("files");
  const repo = repoOfFile(path, useRepos());
  const [loaded, setLoaded] = useState<Loaded | null>(null);
  const [reloads, setReloads] = useState(0);
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState("");
  const [saving, setSaving] = useState(false);
  const [conflict, setConflict] = useState(false);

  useEffect(() => {
    let active = true;
    fetchFileContent(path).then(
      (content) => active && setLoaded({ path, content, error: null }),
      (cause) =>
        active &&
        setLoaded({
          path,
          content: null,
          error:
            cause instanceof Error
              ? cause.message
              : i18n.t("files:fileViewer.failedToLoadFile"),
        })
    );
    return () => {
      active = false;
    };
  }, [path, reloads]);

  const current = loaded?.path === path ? loaded : null;
  const content = current?.content ?? null;
  const editable = content?.encoding === "utf-8" && !content.truncated;
  const dirty = editing && content !== null && draft !== (content.text ?? "");

  function startEdit() {
    setDraft(content?.text ?? "");
    setConflict(false);
    setEditing(true);
  }

  async function save() {
    if (!content || saving || !dirty) {
      return;
    }
    setSaving(true);
    setConflict(false);
    const next = await saveFileContent(path, draft, content.sha256);
    if (next === FILE_CONFLICT) {
      setConflict(true);
    } else if (next !== OpRes.fail) {
      setLoaded({ path, content: next, error: null });
      setEditing(false);
    }
    setSaving(false);
  }

  return (
    <div className="viewer">
      {editable &&
        !editing &&
        actions &&
        createPortal(
          <Button onClick={startEdit}>{t("common:general.edit")}</Button>,
          actions
        )}
      <ViewerHead>
        {repo && (
          <Badge
            variant={repo.dirty ? "attention" : "neutral"}
            mono
            className="viewer-branch"
            title={
              repo.dirty
                ? t("fileViewer.uncommittedChangesInThis")
                : t("fileViewer.clean")
            }
          >
            {repo.branch}
          </Badge>
        )}
        {content && (
          <div className="viewer-meta">
            {content.encoding === "utf-8" && content.text !== undefined && (
              <>{t("fileViewer.lines", { n: lineCount(content.text) })} · </>
            )}
            {formatSize(content.size)} · {formatMtime(content.mtime)}
          </div>
        )}
      </ViewerHead>
      {!current && (
        <EmptyState tone="loading">{t("common:general.loading")}</EmptyState>
      )}
      {current?.error && (
        <StatusText variant="panel-error">{current.error}</StatusText>
      )}
      {content?.encoding === "binary" && (
        <EmptyState>{t("fileViewer.binaryFile")}</EmptyState>
      )}
      {content?.encoding === "utf-8" && (
        <>
          {content.truncated && (
            <Banner variant="warn" className="viewer-notice">
              {t("fileViewer.fileTruncatedShowingThe")}
            </Banner>
          )}
          {editing && (
            <div className="viewer-actions">
              <Button
                variant="primary"
                disabled={!dirty || saving}
                onClick={() => void save()}
              >
                {saving ? "Saving…" : "Save"}
              </Button>
              <Button
                disabled={saving}
                onClick={() => {
                  setEditing(false);
                  setConflict(false);
                }}
              >
                {t("common:general.cancel")}
              </Button>
              {dirty && (
                <span className="viewer-meta">
                  {t("fileViewer.unsavedChanges")}
                </span>
              )}
            </div>
          )}
          {conflict && (
            <StatusText variant="panel-error" role="alert">
              {t("fileViewer.changedOnDisk")}{" "}
              <Button
                onClick={() => {
                  setEditing(false);
                  setConflict(false);
                  setReloads((n) => n + 1);
                }}
              >
                {t("fileViewer.reload")}
              </Button>
            </StatusText>
          )}
          {editing ? (
            <textarea
              className="editor"
              aria-label={t("fileViewer.fileEditor")}
              spellCheck={false}
              value={draft}
              onChange={(event) => setDraft(event.target.value)}
              onKeyDown={(event) => {
                if (
                  (event.ctrlKey || event.metaKey) &&
                  event.key.toLowerCase() === "s"
                ) {
                  event.preventDefault();
                  void save();
                }
              }}
            />
          ) : (
            <CodeView text={content.text ?? ""} />
          )}
        </>
      )}
    </div>
  );
}

function CodeView({ text }: { text: string }) {
  const { t } = useTranslation("files");
  const lines = text.split("\n");
  if (lines.length > 1 && lines.at(-1) === "") {
    lines.pop();
  }
  return (
    <CodeLines aria-label={t("fileViewer.fileContent")}>
      {lines.map((line, index) => (
        <div key={index} className="ln">
          <span>{index + 1}</span>
          <span>{line || " "}</span>
        </div>
      ))}
    </CodeLines>
  );
}
