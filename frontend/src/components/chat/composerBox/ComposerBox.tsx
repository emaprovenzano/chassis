import "./ComposerBox.scss";
import {
  type ChangeEvent,
  type ClipboardEvent,
  type DragEvent,
  type KeyboardEvent,
  type RefObject,
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
} from "react";
import { ArrowUp } from "@phosphor-icons/react";
import { useTranslation } from "react-i18next";
import { useComposerSources } from "@/contexts/ComposerSourcesContext";
import type { useComposerSuggestions } from "@/hooks/useComposerSuggestions";
import type { AttachmentsController } from "@/hooks/useAttachments";
import AttachButton from "@/components/chat/attachButton/AttachButton";
import AttachmentCard from "@/components/chat/attachmentCard/AttachmentCard";
import FileMentions from "@/components/chat/fileMentions/FileMentions";
import { mentionedFiles } from "@/utils/MentionSearchUtils";
import { showWarnToast } from "@/utils/feedback/ToastUtils";

interface ComposerBoxProps {
  draft: string;
  onDraft: (value: string) => void;
  /** The suggestion state of `useComposerSuggestions`; the parent also needs it for its key handler. */
  sug: ReturnType<typeof useComposerSuggestions>;
  textareaRef: RefObject<HTMLTextAreaElement | null>;
  /** The attachments of this composer: the hook's state and actions. */
  attachments: AttachmentsController;
  placeholder: string;
  rows: number;
  autoFocus?: boolean;
  onKeyDown: (event: KeyboardEvent<HTMLTextAreaElement>) => void;
  send: { canSend: boolean; onSend: () => void; label: string; title: string };
  /** When given, the send button is replaced by Stop (a turn is running). */
  stop?: { stopping: boolean; onStop: () => void };
  barClassName?: string;
}

function hasFiles(dataTransfer: DataTransfer | null): boolean {
  if (!dataTransfer) {
    return false;
  }
  const types = dataTransfer.types ? Array.from(dataTransfer.types) : [];
  return (
    types.includes("Files") ||
    (dataTransfer.files?.length ?? 0) > 0 ||
    (dataTransfer.items?.length ?? 0) > 0
  );
}

async function filesFromDrop(
  dataTransfer: DataTransfer
): Promise<{ files: File[]; hasFolder: boolean }> {
  const items = dataTransfer.items ? Array.from(dataTransfer.items) : [];
  const files: File[] = [];
  let hasFolder = false;
  for (const item of items) {
    const entry =
      typeof item.webkitGetAsEntry === "function"
        ? item.webkitGetAsEntry()
        : null;
    if (!entry) {
      continue;
    }
    if (entry.isDirectory) {
      hasFolder = true;
      continue;
    }
    if (
      entry.isFile &&
      typeof (entry as FileSystemFileEntry).file === "function"
    ) {
      const file = await new Promise<File | null>((resolve) => {
        (entry as FileSystemFileEntry).file(
          (found) => resolve(found),
          () => resolve(null)
        );
      });
      if (file) {
        files.push(file);
      }
    }
  }
  if (files.length > 0 || hasFolder) {
    return { files, hasFolder };
  }
  return {
    files: dataTransfer.files ? Array.from(dataTransfer.files) : [],
    hasFolder: false,
  };
}

/**
 * The input box shared by the conversation composer and the new-session form: the attachment and
 * `@` cards above the text area, its `/` and `@` suggestions, the attach button, drop and paste
 * of files, and the send (or stop) button.
 */
export default function ComposerBox({
  draft,
  onDraft,
  sug,
  textareaRef,
  attachments,
  placeholder,
  rows,
  autoFocus,
  onKeyDown,
  send,
  stop,
  barClassName,
}: ComposerBoxProps) {
  const { t } = useTranslation("chat");
  const { filePaths } = useComposerSources();
  const barClass = ["comp-bar", barClassName].filter(Boolean).join(" ");
  // The list is complete and scrolls: the arrows keep the highlighted row in view.
  const listRef = useRef<HTMLUListElement>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);
  const [dragging, setDragging] = useState(false);
  useEffect(() => {
    if (!sug.popupOpen) {
      return;
    }
    listRef.current
      ?.querySelector<HTMLElement>("li.on")
      ?.scrollIntoView?.({ block: "nearest" });
  }, [sug.activeIndex, sug.popupOpen]);
  // One line to start with, then as tall as the text (typed or pasted); the CSS max-height is the
  // cap, past it the box scrolls inside. No text (after a send) brings it back to the first size.
  useLayoutEffect(() => {
    const box = textareaRef.current;
    if (!box) {
      return;
    }
    box.style.height = "auto";
    if (box.scrollHeight > 0) {
      box.style.height = `${box.scrollHeight}px`;
    }
  }, [draft, textareaRef]);
  // A file dropped anywhere else on the page does nothing: without this the window leaves
  // chassis and opens the file.
  useEffect(() => {
    function block(event: globalThis.DragEvent) {
      if (!hasFiles(event.dataTransfer)) {
        return;
      }
      event.preventDefault();
    }
    window.addEventListener("dragover", block);
    window.addEventListener("drop", block);
    return () => {
      window.removeEventListener("dragover", block);
      window.removeEventListener("drop", block);
    };
  }, []);

  function pickFiles(event: ChangeEvent<HTMLInputElement>) {
    const picked = event.target.files;
    if (picked && picked.length > 0) {
      attachments.add(Array.from(picked));
    }
    event.target.value = "";
  }

  function pasteFiles(event: ClipboardEvent<HTMLDivElement>) {
    const clipboard = event.clipboardData;
    const files = clipboard?.files;
    if (!files || files.length === 0) {
      return;
    }
    // A copy from a document carries text and a file: the text wins.
    if ((clipboard.getData("text/plain") ?? "").length > 0) {
      return;
    }
    event.preventDefault();
    attachments.add(Array.from(files));
  }

  function dragOver(event: DragEvent<HTMLDivElement>) {
    if (!hasFiles(event.dataTransfer)) {
      return;
    }
    event.preventDefault();
    event.dataTransfer.dropEffect = "copy";
    setDragging(true);
  }

  function dragLeave(event: DragEvent<HTMLDivElement>) {
    const next = event.relatedTarget as Node | null;
    if (next && event.currentTarget.contains(next)) {
      return;
    }
    setDragging(false);
  }

  function dropFiles(event: DragEvent<HTMLDivElement>) {
    if (!hasFiles(event.dataTransfer)) {
      return;
    }
    event.preventDefault();
    event.stopPropagation();
    setDragging(false);
    const dataTransfer = event.dataTransfer;
    void filesFromDrop(dataTransfer).then(({ files, hasFolder }) => {
      if (hasFolder) {
        showWarnToast(t("attachments.noFolders"));
      }
      if (files.length > 0) {
        attachments.add(files);
      }
    });
  }

  const mentions = mentionedFiles(draft, filePaths);
  const hasCards = attachments.items.length > 0 || mentions.length > 0;
  const sendBlocked = attachments.uploading || attachments.failed;
  const boxClass = ["comp-in", dragging && "is-dropping"]
    .filter(Boolean)
    .join(" ");
  return (
    <div
      className={boxClass}
      onPaste={pasteFiles}
      onDragEnter={dragOver}
      onDragOver={dragOver}
      onDragLeave={dragLeave}
      onDrop={dropFiles}
    >
      {dragging && (
        <div className="comp-drop" role="presentation">
          {t("attachments.dropHere")}
        </div>
      )}
      <div
        className={["comp-files", hasCards && "is-open"]
          .filter(Boolean)
          .join(" ")}
      >
        {attachments.items.map((item) => (
          <AttachmentCard
            key={item.key}
            name={item.name}
            size={item.size}
            mime={item.mime}
            previewUrl={item.previewUrl}
            status={item.status}
            onRemove={() => attachments.remove(item.key)}
            onRetry={
              item.status === "failed"
                ? () => attachments.retry(item.key)
                : undefined
            }
          />
        ))}
        <FileMentions text={draft} paths={filePaths} onChange={onDraft} />
      </div>
      <div className="comp-ta">
        {sug.popupOpen && (
          <ul
            className="sugg"
            role="listbox"
            aria-label={t("composerBox.suggestions")}
            ref={listRef}
          >
            {sug.emptyNotice && (
              <li className="sugg-empty">{t("composer.noAgentCommands")}</li>
            )}
            {sug.suggestions.map((suggestion, index) => (
              <li
                key={suggestion.key}
                role="option"
                aria-selected={index === sug.activeIndex}
                className={index === sug.activeIndex ? "on" : ""}
                onMouseDown={(event) => {
                  event.preventDefault();
                  sug.choose(suggestion);
                }}
                onMouseEnter={() => sug.setActiveIndex(index)}
              >
                <span className="sugg-main">
                  <span className="mono">{suggestion.label}</span>
                  {suggestion.hint && (
                    <span className="sugg-hint">{suggestion.hint}</span>
                  )}
                  {suggestion.source && (
                    <span className="sugg-src">{suggestion.source}</span>
                  )}
                </span>
                {suggestion.description && (
                  <span className="sugg-desc" title={suggestion.description}>
                    {suggestion.description}
                  </span>
                )}
              </li>
            ))}
          </ul>
        )}
        <textarea
          ref={textareaRef}
          aria-label={t("shared.message")}
          placeholder={placeholder}
          rows={rows}
          autoFocus={autoFocus}
          value={draft}
          onChange={(event) => {
            onDraft(event.target.value);
            sug.setCaret(event.target.selectionStart);
          }}
          onSelect={(event) => sug.setCaret(event.currentTarget.selectionStart)}
          onKeyDown={onKeyDown}
        />
      </div>
      <div className={barClass}>
        <AttachButton onClick={() => fileInputRef.current?.click()} />
        <input
          ref={fileInputRef}
          className="comp-file-input"
          type="file"
          multiple
          hidden
          onChange={pickFiles}
        />
        <span className="sp" />
        {stop ? (
          <button
            type="button"
            className="stop"
            disabled={stop.stopping}
            onClick={stop.onStop}
          >
            {t("composerBox.stop")}
          </button>
        ) : (
          <button
            type="button"
            className="send"
            disabled={!send.canSend || sendBlocked}
            onClick={send.onSend}
            aria-label={send.label}
            title={send.title}
          >
            <ArrowUp className="ic" aria-hidden="true" />
          </button>
        )}
      </div>
    </div>
  );
}
