import "./ApprovalCard.scss";
import {
  Fragment,
  useEffect,
  useRef,
  useState,
  type KeyboardEvent,
  type ReactNode,
} from "react";
import {
  Check,
  ShieldCheck,
  Infinity as InfinityIcon,
  X,
} from "@phosphor-icons/react";
import {
  commandFolders,
  commandText,
  commandTexts,
  diffItems,
  relativePath,
  visibleText,
} from "@/utils/AcpContentUtils";
import type {
  ApprovalDecision,
  PermissionOption,
  ToolKind,
} from "@/globals/ts/types/DataInterfaces";
import TextDiff from "@/components/runs/textDiff/TextDiff";
import { summarizeToolInput } from "@/utils/TimelineUtils";
import { readableToolName, toolCallName } from "@/utils/ChassisToolUtils";
import { viewKind } from "@/utils/ToolViewUtils";
import { useTranslation } from "react-i18next";
import {
  decisionForOption,
  type ApprovalCardState,
} from "@/services/SessionsApprovalsService";
import Badge from "@/components/ui/badge/Badge";
import TimelineCard from "@/components/ui/timelineCard/TimelineCard";
import Button from "@/components/ui/button/Button";
import BodyBlock from "@/components/ui/bodyBlock/BodyBlock";
import Terminal from "@/components/ui/terminal/Terminal";
import CodeBlock from "@/components/ui/codeBlock/CodeBlock";

interface ApprovalCardProps {
  approval: ApprovalCardState;
  busy: boolean;
  onDecide: (
    approvalId: string,
    decision: ApprovalDecision,
    message?: string
  ) => void;
  /** Answer ``a`` / ``d`` anywhere on the page (not while typing); the pinned card of the session. */
  global?: boolean;
  /** Who asks, as the card says it ("Sonnet wants to edit …"); the agent when unknown. */
  who?: string;
  /** The session's project folder: paths in the card are shown relative to it. */
  root?: string;
}

const DECISION_LABELS: Record<string, string> = {
  allow: "chat:approvalCard.approved",
  allow_always: "chat:approvalCard.alwaysAllowed",
  deny: "chat:approvalCard.denied",
  resolved: "chat:approvalCard.resolved",
  expired: "chat:approvalCard.expired",
};

/** The option kinds the card words itself; an agent's own name for them is not shown. */
const OPTION_KIND_LABELS: Record<string, string> = {
  allow_once: "chat:approvalCard.approve",
  allow_always: "chat:approvalCard.alwaysAllowForThis",
  reject_once: "chat:approvalCard.deny",
  reject_always: "chat:approvalCard.deny",
};

/** What the agent wants to do, by the tool's kind ("wants to <action>"). */
const ACTION_LABELS: Record<ToolKind, string> = {
  read: "chat:approvalCard.action.read",
  edit: "chat:approvalCard.action.edit",
  delete: "chat:approvalCard.action.delete",
  move: "chat:approvalCard.action.move",
  search: "chat:approvalCard.action.search",
  execute: "chat:approvalCard.action.execute",
  think: "chat:approvalCard.action.other",
  fetch: "chat:approvalCard.action.fetch",
  switch_mode: "chat:approvalCard.action.switch_mode",
  other: "chat:approvalCard.action.other",
};

function approvalName(approval: ApprovalCardState): string {
  const call = approval.toolCall;
  const name = toolCallName({
    name: call?.name ?? null,
    rawInput: approvalInput(approval),
    view: approval.view,
  });
  return readableToolName(name ?? approval.tool_name);
}

function approvalInput(
  approval: ApprovalCardState
): Record<string, unknown> | null {
  const raw = approval.toolCall?.rawInput;
  if (raw !== null && typeof raw === "object" && !Array.isArray(raw)) {
    return raw as Record<string, unknown>;
  }
  return approval.input;
}

function approvalKind(approval: ApprovalCardState): ToolKind {
  const byView = viewKind(approval.view);
  if (byView) {
    return byView;
  }
  const kind = approval.toolCall?.kind;
  if (kind) {
    return kind;
  }
  return approvalName(approval).toLowerCase() === "bash" ? "execute" : "other";
}

/** The action's word: an edit whose diffs all start from nothing creates the file. */
function approvalAction(approval: ApprovalCardState): string {
  const kind = approvalKind(approval);
  const diffs = diffItems(approval.toolCall?.content);
  const creates =
    kind === "edit" && diffs.length > 0 && diffs.every((part) => !part.oldText);
  return creates ? "chat:approvalCard.action.create" : ACTION_LABELS[kind];
}

/** The file the request is about (relative to the project), else a short summary of the input. */
function approvalTarget(approval: ApprovalCardState, root?: string): string {
  const input = approvalInput(approval);
  const diffs = diffItems(approval.toolCall?.content);
  // An agent may give the working folder as the location of a command (OpenCode).
  if (diffs.length === 0 && commandTexts(input).length > 0) {
    return summarizeToolInput({ command: commandText(input) });
  }
  const path =
    diffs[0]?.path ??
    approval.toolCall?.locations?.[0]?.path ??
    [input?.file_path, input?.filePath, input?.path, input?.notebook_path].find(
      (value): value is string => typeof value === "string" && value !== ""
    );
  if (path) {
    return relativePath(path, root);
  }
  const summary = summarizeToolInput(input);
  if (summary) {
    return summary;
  }
  return readableToolName(approval.toolCall?.title ?? approval.tool_name);
}

function ApprovalPreview({
  approval,
  root,
  json,
}: {
  approval: ApprovalCardState;
  root?: string;
  /** The whole input as JSON, shown on demand. */
  json: boolean;
}) {
  const input = approvalInput(approval);
  const diffs = diffItems(approval.toolCall?.content);
  const commands = commandTexts(input);
  const { t } = useTranslation("chat");
  const folders = commands.length > 0 ? commandFolders(input, root) : [];

  return (
    <>
      {folders.map((folder) => (
        <p key={folder} className="perm-path">
          {t("approvalCard.inFolder")} <code>{visibleText(folder)}</code>
        </p>
      ))}
      {commands.map((command, index) => (
        <Terminal key={index} className="perm-term">
          <span className="terminal__dim">$</span> {visibleText(command)}
        </Terminal>
      ))}
      {diffs.length > 0 && (
        <BodyBlock className="perm-diff">
          {diffs.map((part, index) => (
            <Fragment key={index}>
              {diffs.length > 1 && (
                <p className="perm-path">
                  <code>{visibleText(relativePath(part.path, root))}</code>
                </p>
              )}
              <TextDiff oldText={part.oldText ?? ""} newText={part.newText} />
            </Fragment>
          ))}
        </BodyBlock>
      )}
      {json && input && (
        <BodyBlock className="perm-diff">
          <CodeBlock>{visibleText(JSON.stringify(input, null, 2))}</CodeBlock>
        </BodyBlock>
      )}
    </>
  );
}

function optionGlyph(option: PermissionOption): ReactNode {
  if (option.kind === "allow_always" || option.kind === "reject_always") {
    return <InfinityIcon className="ic" aria-hidden="true" />;
  }
  if (option.kind === "reject_once") {
    return <X className="ic" aria-hidden="true" />;
  }
  return <Check className="ic" aria-hidden="true" />;
}

function optionVariant(option: PermissionOption): "primary" | "secondary" {
  return option.kind === "allow_once" ? "primary" : "secondary";
}

/**
 * Pending permission request with the design's approve/deny/always actions; the buttons are the
 * ACP options the agent offered (Claude translates three, so the card looks as it did). Once
 * resolved it collapses to a single line and stays in the thread.
 */
export default function ApprovalCard({
  approval,
  busy,
  onDecide,
  global = false,
  who,
  root,
}: ApprovalCardProps) {
  const { t } = useTranslation("chat");
  /** The card's word for the option's kind; the agent's own name when the kind has no word. */
  const optionName = (option: PermissionOption) => {
    const label = OPTION_KIND_LABELS[option.kind];
    return label ? t(label) : option.name;
  };
  /** Whether two options of the card share this kind: then the agent's name is the detail. */
  const sharedKind = (option: PermissionOption) =>
    approval.options.filter((other) => other.kind === option.kind).length > 1;
  const [reason, setReason] = useState("");
  const input = approvalInput(approval);
  const commands = commandTexts(input);
  const diffs = diffItems(approval.toolCall?.content);
  const hasBody = diffs.length > 0 || commands.length > 0;
  const [json, setJson] = useState(!hasBody && input !== null);
  const pending = approval.decision === null;
  const target = approvalTarget(approval, root);
  const mcpLabel =
    approval.view?.type === "other" && approval.view.label.includes(" · ")
      ? readableToolName(approval.view.label)
      : null;
  const reference = visibleText(mcpLabel ?? target);
  const wants = t("approvalCard.wants", {
    who: who ?? t("approvalCard.agent"),
    action: t(
      mcpLabel ? "chat:approvalCard.action.mcp" : approvalAction(approval)
    ),
  });
  const name = mcpLabel ? wants : approvalName(approval);

  /** Returns true when the key was an answer; ignores typing and modified keys. */
  function answer(event: {
    key: string;
    repeat: boolean;
    ctrlKey: boolean;
    metaKey: boolean;
    altKey: boolean;
    target: EventTarget | null;
    preventDefault: () => void;
  }): boolean {
    if (
      busy ||
      event.repeat ||
      event.ctrlKey ||
      event.metaKey ||
      event.altKey
    ) {
      return false;
    }
    const key = event.key.toLowerCase();
    if (key !== "a" && key !== "d") {
      return false;
    }
    const element = event.target as HTMLElement | null;
    const tag = element?.tagName ?? "";
    if (
      tag === "INPUT" ||
      tag === "TEXTAREA" ||
      tag === "SELECT" ||
      element?.isContentEditable
    ) {
      return false;
    }
    event.preventDefault();
    onDecide(
      approval.approval_id,
      key === "a" ? "allow" : "deny",
      key === "d" ? reason.trim() || undefined : undefined
    );
    return true;
  }

  function handleKeyDown(event: KeyboardEvent<HTMLDivElement>) {
    answer(event);
  }

  // The latest closure is kept in a ref so the page-level listener never goes stale.
  const answerRef = useRef(answer);
  useEffect(() => {
    answerRef.current = answer;
  });
  const listening = global && pending;
  useEffect(() => {
    if (!listening) {
      return;
    }
    function onKey(event: globalThis.KeyboardEvent) {
      if (!event.defaultPrevented) {
        answerRef.current(event);
      }
    }
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [listening]);

  if (!pending) {
    const label = t(
      DECISION_LABELS[approval.decision ?? "resolved"] ??
        "chat:approvalCard.resolved"
    );
    return (
      <div
        className={`perm perm--resolved perm--${approval.decision}`}
        aria-label={t("approvalCard.request", { name, label })}
      >
        <TimelineCard
          icon={<ShieldCheck className="ic" aria-hidden="true" />}
          name={name}
          reference={reference}
          meta={label}
          result={approval.decision === "deny" ? "fail" : "ok"}
        >
          <ApprovalPreview approval={approval} root={root} json={false} />
        </TimelineCard>
      </div>
    );
  }

  return (
    <div
      id={`approval-${approval.approval_id}`}
      className="perm"
      tabIndex={0}
      role="group"
      aria-label={t("approvalCard.approvalNeededFor", { name })}
      onKeyDown={handleKeyDown}
    >
      <TimelineCard
        tone="pending"
        icon={<ShieldCheck className="ic" aria-hidden="true" />}
        name={wants}
        reference={reference}
        meta={
          <Badge variant="attention" dot="attention" pulse>
            {t("approvalCard.waiting")}
          </Badge>
        }
        defaultOpen
      >
        <ApprovalPreview approval={approval} root={root} json={json} />
        <div className="acts">
          <input
            className="perm-reason"
            type="text"
            placeholder={t("approvalCard.reasonOptional")}
            aria-label={t("approvalCard.reasonForDenying")}
            value={reason}
            onChange={(event) => setReason(event.target.value)}
          />
          {approval.options.length > 0 ? (
            approval.options.map((option) => {
              const decision = decisionForOption(option);
              return (
                <Button
                  key={option.optionId}
                  variant={optionVariant(option)}
                  // "Always allow" keeps its short label; the tooltip says the exact scope.
                  title={
                    option.kind === "allow_always" && approval.alwaysScope
                      ? t(
                          `approvalCard.alwaysScope.${approval.alwaysScope.kind}`,
                          { value: visibleText(approval.alwaysScope.value) }
                        )
                      : undefined
                  }
                  disabled={busy || decision === "resolved"}
                  onClick={() =>
                    onDecide(
                      approval.approval_id,
                      decision === "resolved" ? "deny" : decision,
                      decision === "deny"
                        ? reason.trim() || undefined
                        : undefined
                    )
                  }
                >
                  {optionGlyph(option)}
                  <span className="perm-option">
                    {optionName(option)}
                    {OPTION_KIND_LABELS[option.kind] && sharedKind(option) ? (
                      <>
                        {" "}
                        <span className="perm-option__detail">
                          {option.name}
                        </span>
                      </>
                    ) : null}
                  </span>
                </Button>
              );
            })
          ) : (
            <>
              <Button
                variant="primary"
                disabled={busy}
                onClick={() => onDecide(approval.approval_id, "allow")}
              >
                <Check className="ic" aria-hidden="true" />
                {t("approvalCard.approve")}
              </Button>
              <Button
                disabled={busy}
                onClick={() =>
                  onDecide(
                    approval.approval_id,
                    "deny",
                    reason.trim() || undefined
                  )
                }
              >
                <X className="ic" aria-hidden="true" />
                {t("approvalCard.deny")}
              </Button>
              {approval.alwaysScope && (
                <Button
                  disabled={busy}
                  onClick={() => onDecide(approval.approval_id, "allow_always")}
                >
                  <InfinityIcon className="ic" aria-hidden="true" />
                  {t("approvalCard.alwaysAllowForThis")}
                </Button>
              )}
            </>
          )}
          <span className="sp" />
          {approvalInput(approval) && (
            <Button
              variant="ghost"
              aria-pressed={json}
              onClick={() => setJson((open) => !open)}
            >
              {t(json ? "approvalCard.hideJson" : "approvalCard.showJson")}
            </Button>
          )}
          <span className="perm-hint">{t("approvalCard.aApproveDDeny")}</span>
        </div>
      </TimelineCard>
    </div>
  );
}
