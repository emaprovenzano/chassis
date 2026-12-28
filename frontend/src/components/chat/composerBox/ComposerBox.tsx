import "./ComposerBox.scss";
import {
  type KeyboardEvent,
  type RefObject,
  useEffect,
  useLayoutEffect,
  useRef,
} from "react";
import { ArrowUp } from "@phosphor-icons/react";
import { useTranslation } from "react-i18next";
import { useComposerSources } from "@/contexts/ComposerSourcesContext";
import type { useComposerSuggestions } from "@/hooks/useComposerSuggestions";
import AttachButton from "@/components/chat/attachButton/AttachButton";
import FileMentions from "@/components/chat/fileMentions/FileMentions";

interface ComposerBoxProps {
  draft: string;
  onDraft: (value: string) => void;
  /** The suggestion state of `useComposerSuggestions`; the parent also needs it for its key handler. */
  sug: ReturnType<typeof useComposerSuggestions>;
  textareaRef: RefObject<HTMLTextAreaElement | null>;
  placeholder: string;
  rows: number;
  autoFocus?: boolean;
  onKeyDown: (event: KeyboardEvent<HTMLTextAreaElement>) => void;
  send: { canSend: boolean; onSend: () => void; label: string; title: string };
  /** When given, the send button is replaced by Stop (a turn is running). */
  stop?: { stopping: boolean; onStop: () => void };
  barClassName?: string;
}

/**
 * The input box shared by the conversation composer and the new-session form: the text area with
 * its `/` and `@` suggestions and file mentions, the attach button and the send (or stop) button.
 * The text area grows with its text up to a cap. What surrounds it (permission mode, kind, model pickers) stays with each screen.
 */
export default function ComposerBox({
  draft,
  onDraft,
  sug,
  textareaRef,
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
  return (
    <div className="comp-in">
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
        <FileMentions text={draft} paths={filePaths} onChange={onDraft} />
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
        <AttachButton />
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
            disabled={!send.canSend}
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
