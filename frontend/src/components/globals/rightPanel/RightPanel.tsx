import "./RightPanel.scss";
import { useState } from "react";
import { Copy, X } from "@phosphor-icons/react";
import { useTranslation } from "react-i18next";
import FileViewer from "@/components/files/fileViewer/FileViewer";
import MemoryViewer from "@/components/memory/memoryViewer/MemoryViewer";
import IconButton from "@/components/ui/iconButton/IconButton";
import { copyToClipboard } from "@/services/ExportMarkdownService";
import type { Viewer } from "@/globals/ts/types/DataInterfaces";

interface RightPanelProps {
  width: number;
  /** The file or memory note shown beside the chat. */
  viewer: Viewer;
  onClose: () => void;
}

/**
 * The side panel: one file or memory note next to the chat, opened by picking it in the Files list,
 * in the memory modal or from a link in the chat. Its header has the path, copy, edit (a file that
 * can be edited puts its button in `actions`) and close.
 */
export default function RightPanel({
  width,
  viewer,
  onClose,
}: RightPanelProps) {
  const { t } = useTranslation("globals");
  const [actions, setActions] = useState<HTMLElement | null>(null);
  const path = viewer.path;
  return (
    <aside
      className="rp"
      style={{ width: `${width / 16}rem` }}
      aria-label={t("rightPanel.sidePanel")}
    >
      <header className="rp-h">
        <h1 className="rp-title" title={path}>
          {path}
        </h1>
        <IconButton
          onClick={() => void copyToClipboard(path)}
          aria-label={t("rightPanel.copyPath")}
          title={t("rightPanel.copyPath")}
        >
          <Copy className="ic" aria-hidden="true" />
        </IconButton>
        <span className="rp-actions" ref={setActions} />
        <IconButton
          onClick={onClose}
          aria-label={t("rightPanel.closePanel")}
          title={t("rightPanel.closePanel")}
        >
          <X className="ic" aria-hidden="true" />
        </IconButton>
      </header>
      <div className="rp-body">
        {viewer.kind === "file" ? (
          <FileViewer key={viewer.path} path={viewer.path} actions={actions} />
        ) : (
          <MemoryViewer key={viewer.path} path={viewer.path} />
        )}
      </div>
    </aside>
  );
}
