import "./ToolCard.scss";
import { useState, type ReactNode } from "react";
import {
  ArrowUpRight,
  Brain,
  ChatText,
  File,
  FileText,
  GitFork,
  MagnifyingGlass,
  PencilSimple,
  TerminalWindow,
  Wrench,
  type Icon,
} from "@phosphor-icons/react";
import {
  chunkText,
  diffItems,
  relativePath,
  stripOutputFence,
} from "@/utils/AcpContentUtils";
import type { ToolKind } from "@/globals/ts/types/DataInterfaces";
import type { RunSummary } from "@/globals/ts/types/ResInterfaces";
import PlanCard from "@/components/chat/planCard/PlanCard";
import { useTranslation } from "react-i18next";
import i18n from "@/libs/lang/i18n";
import ProviderBadge from "@/components/sessions/providerBadge/ProviderBadge";
import StatusPill from "@/components/sessions/statusPill/StatusPill";
import { displayStatus, repoLabel } from "@/services/RunsService";
import type { DisplayStatus } from "@/globals/ts/types/DataInterfaces";
import TextDiff from "@/components/runs/textDiff/TextDiff";
import { totalStats, type DiffStats } from "@/utils/LineDiffUtils";
import {
  chassisToolKeys,
  memoryToolVerbKey,
  readableToolName,
  toolCallName,
} from "@/utils/ChassisToolUtils";
import { isSubagentView, viewKind, viewLabel } from "@/utils/ToolViewUtils";
import { useRevealTool } from "@/contexts/RevealToolContext";
import {
  callOutputText,
  isSubagentTool,
  summarizeToolInput,
  type TimelineNode,
  type TimelineToolNode,
  type ToolCallState,
} from "@/utils/TimelineUtils";
import TimelineCard, {
  type CardResult,
} from "@/components/ui/timelineCard/TimelineCard";
import Button from "@/components/ui/button/Button";
import BodyBlock from "@/components/ui/bodyBlock/BodyBlock";
import Terminal from "@/components/ui/terminal/Terminal";
import CodeBlock from "@/components/ui/codeBlock/CodeBlock";

const KIND_ICONS: Record<ToolKind, Icon> = {
  read: FileText,
  edit: PencilSimple,
  delete: Wrench,
  move: Wrench,
  search: MagnifyingGlass,
  execute: TerminalWindow,
  think: ChatText,
  fetch: File,
  switch_mode: Wrench,
  other: Wrench,
};

/** The call's kind: what chassis says it is, else the ACP kind for an older log. */
function callKind(call: ToolCallState): ToolKind {
  return viewKind(call.view) ?? call.kind ?? "other";
}

/** The verb of the call's kind ("Read", "Run"); a subagent or a call of no known kind keeps its tool name. */
function toolLabel(call: ToolCallState): string {
  const keys = chassisToolKeys(toolCallName(call));
  if (keys) {
    if (keys.verb === "runs:chassisTool.ask") {
      return i18n.t(keys.verb);
    }
    return `${i18n.t(keys.group)} · ${i18n.t(keys.verb)}`;
  }
  return readableToolName(viewLabel(call.view, call.name));
}

/** Icon from the chassis view first; a subagent and a memory tool keep their own glyph. */
function toolGlyph(call: ToolCallState): ReactNode {
  if (isSubagentView(call.view) || isSubagentTool(call.name)) {
    return <GitFork className="ic" aria-hidden="true" />;
  }
  if (memoryToolVerbKey(toolCallName(call))) {
    return <Brain className="ic" aria-hidden="true" />;
  }
  const Glyph = KIND_ICONS[callKind(call)] ?? Wrench;
  return <Glyph className="ic" aria-hidden="true" />;
}

/** A running command or subagent shows its output; once finished every call is one line. */
function defaultExpanded(call: ToolCallState): boolean {
  const finished = call.status === "completed" || call.status === "failed";
  return (
    !finished && (callKind(call) === "execute" || isSubagentTool(call.name))
  );
}

function parseTimestamp(value: string | null): number | null {
  if (!value) {
    return null;
  }
  const parsed = Date.parse(value);
  return Number.isFinite(parsed) ? parsed : null;
}

function toolDuration(call: ToolCallState): string | null {
  const start = parseTimestamp(call.startedAt);
  const end = parseTimestamp(call.updatedAt);
  if (start === null || end === null || end < start) {
    return null;
  }
  const seconds = (end - start) / 1000;
  return seconds < 10 ? `${seconds.toFixed(1)}s` : `${Math.round(seconds)}s`;
}

function readLineCount(call: ToolCallState): number | null {
  const text = callOutputText(call);
  if (!text) {
    return null;
  }
  return text.replace(/\n$/, "").split("\n").length;
}

function bashExit(call: ToolCallState): string | null {
  if (call.status !== "completed" && call.status !== "failed") {
    return null;
  }
  const match = callOutputText(call).match(
    /(?:exit(?:ed)?(?: with)? code|exit code:?)\s+(\d+)/i
  );
  if (match) {
    return `exit ${match[1]}`;
  }
  return `exit ${call.status === "failed" ? 1 : 0}`;
}

function findWorkerRun(
  call: ToolCallState,
  runs: RunSummary[],
  parentRunId: string
): RunSummary | null {
  const input = call.rawInput;
  if (!input) {
    return null;
  }
  const description =
    typeof input.description === "string" ? input.description : "";
  const prompt = typeof input.prompt === "string" ? input.prompt : "";
  const taskIds =
    `${description} ${prompt}`.match(/\b[A-Z][A-Z0-9]{0,8}-\d{1,4}[a-z]?\b/g) ??
    [];
  for (const taskId of taskIds) {
    const match = runs.find(
      (run) =>
        run.run_id !== parentRunId &&
        run.task.toLowerCase() === taskId.toLowerCase()
    );
    if (match) {
      return match;
    }
  }
  const needle = description.trim().toLowerCase();
  if (needle) {
    const match = runs.find((run) => run.task.trim().toLowerCase() === needle);
    if (match) {
      return match;
    }
  }
  const children = runs.filter(
    (run) => run.parent === parentRunId && run.run_id !== parentRunId
  );
  return children.length === 1 ? children[0] : null;
}

function taskStatus(
  call: ToolCallState,
  worker: RunSummary | null
): DisplayStatus {
  if (worker) {
    return displayStatus(worker);
  }
  if (call.status === "failed") {
    return "error";
  }
  if (call.status === "completed") {
    return "done";
  }
  return "running";
}

function toolSummaryText(call: ToolCallState, root: string): string {
  const input = call.rawInput;
  if (input && typeof input.file_path === "string" && input.file_path) {
    return relativePath(input.file_path, root);
  }
  return call.view?.summary ?? summarizeToolInput(input);
}

function EmptyMarkers({ call }: { call: ToolCallState }) {
  const { t } = useTranslation("runs");
  if (!call.truncated) {
    return null;
  }
  return (
    <span className="truncated-marker" title={t("toolCard.truncatedTitle")}>
      {t("toolCard.truncated")}
    </span>
  );
}

function DiffStat({ stats }: { stats: DiffStats }) {
  return (
    <span className="stat">
      <span className="a">+{stats.added}</span>{" "}
      <span className="d">−{stats.removed}</span>
    </span>
  );
}

function WorkerHead({
  worker,
  onOpenRun,
}: {
  worker: RunSummary;
  onOpenRun: (runId: string) => void;
}) {
  const { t } = useTranslation("runs");
  useTranslation("runs"); // re-render when the language changes: the helpers use i18n.t
  const bits = [
    repoLabel(worker),
    worker.num_turns !== null
      ? i18n.t("runs:eventStream.turns", { n: worker.num_turns })
      : null,
    worker.cost_usd !== null
      ? i18n.t("runs:toolCard.estCost", { cost: worker.cost_usd.toFixed(2) })
      : null,
  ].filter(Boolean);

  return (
    <div className="wk-head">
      <ProviderBadge
        connection={worker.connection}
        harness={worker.harness}
        model={worker.model}
      />
      <span className="mono">{worker.model}</span>
      {bits.length > 0 && <span className="wk-meta">{bits.join(" · ")}</span>}
      <Button variant="link" onClick={() => onOpenRun(worker.run_id)}>
        {t("toolCard.openWorker")}{" "}
        <ArrowUpRight className="ic" aria-hidden="true" />
      </Button>
    </div>
  );
}

function MiniNode({ node }: { node: TimelineNode }) {
  if (node.type === "plan") {
    return <PlanCard entries={node.entries} />;
  }
  if (node.type === "channel") {
    return null;
  }
  if (node.type === "event") {
    const text = chunkText(node.event.update);
    if (text) {
      return <p className="nest-text">{text}</p>;
    }
    return null;
  }

  const call = node.call;
  const stats = totalStats(diffItems(call.content));
  const duration = toolDuration(call);

  return (
    <div className="mini">
      {toolGlyph(call)}
      <span>{toolLabel(call)}</span>
      <span className="x">{summarizeToolInput(call.rawInput)}</span>
      {stats ? (
        <DiffStat stats={stats} />
      ) : duration ? (
        <span className="t">{duration}</span>
      ) : call.status === "in_progress" || call.status === "pending" ? (
        <StatusPill status="running" />
      ) : null}
    </div>
  );
}

function TaskBody({
  node,
  worker,
  onOpenRun,
}: {
  node: TimelineToolNode;
  worker: RunSummary | null;
  onOpenRun: (runId: string) => void;
}) {
  // What the subagent was asked, the calls it made (nested by the backend view) and its result
  //: the panel beside the chat shows all of it.
  const prompt =
    typeof node.call.rawInput?.prompt === "string"
      ? node.call.rawInput.prompt.trim()
      : "";
  const result = callOutputText(node.call).trim();
  return (
    <BodyBlock>
      {prompt && <p className="nest-text">{prompt}</p>}
      <div className="nest">
        {worker && <WorkerHead worker={worker} onOpenRun={onOpenRun} />}
        {node.children.map((child, index) => (
          <MiniNode key={`${child.type}-${index}`} node={child} />
        ))}
      </div>
      {result && <CodeBlock>{result}</CodeBlock>}
    </BodyBlock>
  );
}

export default function ToolCard({
  node,
  summary,
  runs,
  onOpenRun,
}: {
  node: TimelineToolNode;
  summary: RunSummary;
  runs: RunSummary[];
  onOpenRun: (runId: string) => void;
}) {
  const { t } = useTranslation("runs");
  const call = node.call;
  // The user's own toggle wins; until then the card follows its state (open while it runs).
  const [toggled, setToggled] = useState<boolean | null>(null);
  const expanded = toggled ?? defaultExpanded(call);
  const kind = callKind(call);
  const reveal = useRevealTool();
  const isTask = isSubagentView(call.view) || isSubagentTool(call.name);
  // A subagent row is a way into the panel, not an inline expansion.
  const opensPanel = isTask && reveal.canOpenSubagent;
  const isMemory = memoryToolVerbKey(toolCallName(call)) !== null;
  const isRead = kind === "read" && !isMemory;
  const isBash = kind === "execute";
  const parts = diffItems(call.content);
  const stats = totalStats(parts);
  const duration = toolDuration(call);
  const rawOutput = callOutputText(call);
  const output = isBash ? stripOutputFence(rawOutput) : rawOutput;
  // An edit that ran and failed (not denied or declined): its diff was only proposed.
  const editFailed =
    call.status === "failed" &&
    !call.denied &&
    !call.declined &&
    parts.length > 0;
  const worker = isTask ? findWorkerRun(call, runs, summary.run_id) : null;
  const summaryText = isTask
    ? [
        worker?.task,
        call.view?.summary ??
          (typeof call.rawInput?.description === "string"
            ? call.rawInput.description
            : null),
      ]
        .filter(Boolean)
        .join(" · ") || "subagent"
    : toolSummaryText(call, summary.cwd);

  const metaBits: string[] = [];
  if (isRead) {
    const lines = readLineCount(call);
    if (lines !== null) {
      metaBits.push(i18n.t("files:fileViewer.lines", { n: lines }));
    }
  }
  if (duration) {
    metaBits.push(duration);
  }
  if (isBash) {
    const exit = bashExit(call);
    if (exit) {
      metaBits.push(exit);
    }
  }
  const metaText = isTask ? duration : metaBits.join(" · ");

  const result: CardResult | null =
    call.status === "failed"
      ? "fail"
      : call.status === "completed"
        ? "ok"
        : "running";

  return (
    <TimelineCard
      data-tool-use-id={call.toolCallId}
      icon={toolGlyph(call)}
      name={toolLabel(call)}
      reference={summaryText}
      variant="row"
      meta={
        <>
          {call.denied ? (
            t("toolCard.blocked")
          ) : call.declined ? (
            t("toolCard.declined")
          ) : call.dropped ? (
            t("toolCard.dropped")
          ) : editFailed ? (
            t("toolCard.failed")
          ) : (
            <>
              {stats && <DiffStat stats={stats} />}
              {metaText}
            </>
          )}
          {call.view?.review && (
            <span className={`review is-${call.view.review}`}>
              {t(
                call.view.review === "approved"
                  ? "toolCard.reviewApproved"
                  : "toolCard.reviewDenied"
              )}
            </span>
          )}
          {isTask && <StatusPill status={taskStatus(call, worker)} />}
        </>
      }
      result={result}
      open={opensPanel ? false : expanded}
      onOpenChange={
        opensPanel ? () => reveal.openSubagent(call.toolCallId) : setToggled
      }
    >
      {call.dropped ? null : isTask ? (
        <TaskBody node={node} worker={worker} onOpenRun={onOpenRun} />
      ) : editFailed ? (
        output ? (
          <BodyBlock>
            <CodeBlock>{output}</CodeBlock>
            <EmptyMarkers call={call} />
          </BodyBlock>
        ) : null
      ) : parts.length > 0 ? (
        <BodyBlock>
          {parts.map((part, index) => (
            <TextDiff
              key={index}
              oldText={part.oldText ?? ""}
              newText={part.newText}
            />
          ))}
          <EmptyMarkers call={call} />
        </BodyBlock>
      ) : isBash ? (
        output || call.truncated ? (
          <BodyBlock>
            <Terminal>{output}</Terminal>
            <EmptyMarkers call={call} />
          </BodyBlock>
        ) : null
      ) : isRead ? (
        output ? (
          <BodyBlock>
            <CodeBlock>{output}</CodeBlock>
          </BodyBlock>
        ) : null
      ) : (
        <BodyBlock>
          <CodeBlock>
            {isMemory ? `${toolLabel(call)}\n\n` : ""}
            {JSON.stringify(call.rawInput ?? {}, null, 2)}
            {output ? `\n\n${output}` : ""}
          </CodeBlock>
          <EmptyMarkers call={call} />
        </BodyBlock>
      )}
    </TimelineCard>
  );
}
