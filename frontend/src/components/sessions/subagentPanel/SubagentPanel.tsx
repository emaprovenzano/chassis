import "./SubagentPanel.scss";
import { useTranslation } from "react-i18next";
import type { RunSummary } from "@/globals/ts/types/ResInterfaces";
import { chunkText } from "@/utils/AcpContentUtils";
import {
  callOutputText,
  type TimelineNode,
  type TimelineToolNode,
} from "@/utils/TimelineUtils";
import { formatClock } from "@/services/RunsService";
import Markdown from "@/components/chat/markdown/Markdown";
import ToolCard from "@/components/runs/toolCard/ToolCard";
import SectionLabel from "@/components/ui/sectionLabel/SectionLabel";

interface SubagentPanelProps {
  node: TimelineToolNode;
  summary: RunSummary;
  runs: RunSummary[];
  onOpenRun: (runId: string) => void;
}

function duration(call: TimelineToolNode["call"]): string | null {
  const start = call.startedAt ? Date.parse(call.startedAt) : NaN;
  const end = call.updatedAt ? Date.parse(call.updatedAt) : NaN;
  return Number.isNaN(start) || Number.isNaN(end) || end < start
    ? null
    : formatClock((end - start) / 1000);
}

function text(value: unknown): string {
  return typeof value === "string" ? value.trim() : "";
}

/** What a subagent was asked, the calls it made, its result. */
export default function SubagentPanel({
  node,
  summary,
  runs,
  onOpenRun,
}: SubagentPanelProps) {
  const { t } = useTranslation("sessions");
  const call = node.call;
  const input = call.rawInput ?? {};
  const name =
    call.view?.label || text(input.subagent_type) || t("subagentPanel.title");
  const description = text(input.description);
  const prompt = text(input.prompt);
  const result = callOutputText(call).trim();
  const took = duration(call);
  const status =
    call.status === "failed"
      ? "error"
      : call.status === "completed"
        ? "done"
        : "running";

  return (
    <article className="subpanel" aria-label={name}>
      <header className="subpanel__head">
        <span className={`subpanel__status is-${status}`}>
          {t(`sessionCard.status.${status}`)}
        </span>
        {took && <span className="subpanel__time mono">{took}</span>}
      </header>
      {description && <p className="subpanel__desc">{description}</p>}
      {prompt && (
        <section className="subpanel__section">
          <SectionLabel>{t("subagentPanel.prompt")}</SectionLabel>
          <Markdown text={prompt} />
        </section>
      )}
      {node.children.length > 0 && (
        <section className="subpanel__section">
          <SectionLabel>{t("subagentPanel.calls")}</SectionLabel>
          <div className="subpanel__calls">
            {node.children.map((child: TimelineNode, index) =>
              child.type === "tool" ? (
                <ToolCard
                  key={`${child.call.toolCallId}-${index}`}
                  node={child}
                  summary={summary}
                  runs={runs}
                  onOpenRun={onOpenRun}
                />
              ) : child.type === "event" ? (
                chunkText(child.event.update) ? (
                  <p className="subpanel__text" key={index}>
                    {chunkText(child.event.update)}
                  </p>
                ) : null
              ) : null
            )}
          </div>
        </section>
      )}
      {result && (
        <section className="subpanel__section">
          <SectionLabel>{t("subagentPanel.result")}</SectionLabel>
          <Markdown text={result} />
        </section>
      )}
    </article>
  );
}
