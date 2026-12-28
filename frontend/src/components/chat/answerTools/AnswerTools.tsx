import "./AnswerTools.scss";
import { useState } from "react";
import { Check, Copy, DownloadSimple } from "@phosphor-icons/react";
import type { ChassisEvent } from "@/globals/ts/types/DataInterfaces";
import { useTranslation } from "react-i18next";
import Tooltip from "@/components/ui/tooltip/Tooltip";
import {
  buildExport,
  downloadMarkdown,
  exportFilename,
} from "@/services/ExportMarkdownService";
import IconButton from "@/components/ui/iconButton/IconButton";

interface AnswerActions {
  /** Read when a button is pressed: the full log is not rebuilt on every render. */
  getEvents: () => ChassisEvent[];
  title: string;
  /** Said when there is nothing to copy or export. */
  onEmpty: () => void;
}

interface AnswerToolsProps {
  /** Model and time of the answer, when its header does not already say them. */
  meta?: string;
  /** Copy and export, for the last answer only. */
  actions?: AnswerActions;
}

/**
 * What sits under an answer and shows on hover (always on touch screens): its model and time,
 * and for the last answer copy and export (the same pair as in other chats).
 */
export default function AnswerTools({ meta, actions }: AnswerToolsProps) {
  return (
    <div className="answer-tools">
      {meta && <span className="answer-tools__meta">{meta}</span>}
      {actions && <AnswerActionButtons {...actions} />}
    </div>
  );
}

function AnswerActionButtons({ getEvents, title, onEmpty }: AnswerActions) {
  const { t } = useTranslation("chat");
  const [copied, setCopied] = useState(false);

  async function copy() {
    const text = buildExport(getEvents(), "last", title);
    if (text === null) {
      onEmpty();
      return;
    }
    try {
      await navigator.clipboard.writeText(text.trimEnd());
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1500);
    } catch {
      onEmpty();
    }
  }

  function save() {
    const text = buildExport(getEvents(), "last", title);
    if (text === null) {
      onEmpty();
      return;
    }
    downloadMarkdown(exportFilename(title, "last"), text);
  }

  return (
    <>
      <Tooltip
        content={copied ? t("answerTools.copied") : t("answerTools.copyAnswer")}
        align="start"
      >
        <IconButton
          aria-label={
            copied ? t("answerTools.copied") : t("answerTools.copyAnswer")
          }
          onClick={() => void copy()}
        >
          {copied ? (
            <Check className="ic" aria-hidden="true" />
          ) : (
            <Copy className="ic" aria-hidden="true" />
          )}
        </IconButton>
      </Tooltip>
      <Tooltip content={t("answerTools.exportAnswerMd")} align="start">
        <IconButton aria-label={t("answerTools.exportAnswerMd")} onClick={save}>
          <DownloadSimple className="ic" aria-hidden="true" />
        </IconButton>
      </Tooltip>
    </>
  );
}
