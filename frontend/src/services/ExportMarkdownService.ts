import type { ChassisEvent } from "@/globals/ts/types/DataInterfaces";
import { chunkText, joinAnswerChunk } from "@/utils/AcpContentUtils";
import i18n from "@/libs/lang/i18n";
import { showErrorToast, showWarnToast } from "@/utils/feedback/ToastUtils";
import { isStreamed } from "@/utils/TimelineUtils";

export type ExportScope = "last" | "all";

interface Turn {
  role: "user" | "assistant";
  text: string;
}

/**
 * Context the harness puts in front of a question (memory and rules in a reminder block, a local
 * command's echo): it is not something the user wrote, so it never goes in an export.
 */
const INJECTED =
  /^\s*<(system-reminder|command-[a-z]+|local-command-[a-z]+|user-prompt-submit-hook)\b/i;

/** The text of one user event: the message and the names of its files, unless it is injected. */
function userBlockText(event: ChassisEvent): string | null {
  if (event.update?.sessionUpdate !== "user_message_chunk") {
    return null;
  }
  const text = chunkText(event.update) ?? "";
  const attachments = event.update.attachments ?? [];
  if (text.trim().length > 0 && INJECTED.test(text)) {
    return null;
  }
  const parts: string[] = [];
  if (text.trim().length > 0) {
    parts.push(text.trim());
  }
  if (attachments.length > 0) {
    parts.push(attachments.map((item) => `- ${item.name}`).join("\n"));
  }
  return parts.length > 0 ? parts.join("\n\n") : null;
}

function isUser(event: ChassisEvent): boolean {
  return userBlockText(event) !== null;
}

function isAssistant(event: ChassisEvent): boolean {
  return (
    event.update?.sessionUpdate === "agent_message_chunk" &&
    Boolean(chunkText(event.update)?.trim())
  );
}

/**
 * Questions and answers only: consecutive assistant text blocks form one answer. The pieces of
 * a streamed message (or every piece, with `joinChunks`) of one message are glued as the chat does, not separated
 * by blank lines.
 */
export function conversationTurns(
  events: ChassisEvent[],
  joinChunks?: boolean
): Turn[] {
  // Each turn keeps its blocks as events: the pieces of one streamed message are merged raw (a
  // token may begin or end with the space between two words) and trimmed once, when written.
  const drafts: {
    role: Turn["role"];
    blocks: ChassisEvent[];
    /** The last raw event put in the last block: a piece is glued only when right behind it. */
    tail: ChassisEvent;
  }[] = [];
  let previous: ChassisEvent | null = null;
  for (const event of events) {
    const before = previous;
    previous = event;
    const last = drafts[drafts.length - 1];
    const open = last?.blocks[last.blocks.length - 1];
    // A piece right behind the message being glued continues it, even a lone space.
    const joined =
      (joinChunks ?? isStreamed(event)) &&
      last?.role === "assistant" &&
      last.tail === before
        ? joinAnswerChunk(open, event)
        : null;
    if (joined) {
      last.blocks[last.blocks.length - 1] = joined;
      last.tail = event;
      continue;
    }
    const role = isUser(event)
      ? "user"
      : isAssistant(event)
        ? "assistant"
        : null;
    if (role === null) {
      continue;
    }
    if (role === "assistant" && last?.role === "assistant") {
      last.blocks.push(event);
      last.tail = event;
    } else {
      drafts.push({ role, blocks: [event], tail: event });
    }
  }
  return drafts.map(({ role, blocks }) => ({
    role,
    text: blocks
      .map((block) =>
        role === "user"
          ? (userBlockText(block) ?? "")
          : (chunkText(block.update) ?? "").trim()
      )
      .join("\n\n"),
  }));
}

/** Whether there is an answer to copy or export. */
export function hasAnswer(events: ChassisEvent[]): boolean {
  return conversationTurns(events).some((turn) => turn.role === "assistant");
}

/** Markdown for the last answer or the whole question/answer exchange; ``null`` when empty. */
export function buildExport(
  events: ChassisEvent[],
  scope: ExportScope,
  title: string,
  joinChunks?: boolean
): string | null {
  const turns = conversationTurns(events, joinChunks);
  if (scope === "last") {
    const answer = [...turns]
      .reverse()
      .find((turn) => turn.role === "assistant");
    return answer ? `${answer.text}\n` : null;
  }
  if (turns.length === 0) {
    return null;
  }
  const body = turns
    .map(
      (turn) =>
        `## ${turn.role === "user" ? "You" : "Assistant"}\n\n${turn.text}`
    )
    .join("\n\n");
  return `# ${title}\n\n${body}\n`;
}

export function exportFilename(
  title: string,
  scope: ExportScope,
  now = new Date()
): string {
  const slug =
    title
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, "-")
      .replace(/^-+|-+$/g, "")
      .slice(0, 48) || "session";
  const day = now.toISOString().slice(0, 10);
  return `${slug}-${scope === "last" ? "answer" : "conversation"}-${day}.md`;
}

/** Hand the text to the browser as a ``.md`` download. */
export function downloadMarkdown(filename: string, text: string): void {
  const url = URL.createObjectURL(
    new Blob([text], { type: "text/markdown;charset=utf-8" })
  );
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
}

/** The export came out empty: tell the user. */
export function notifyNothingToExport(): void {
  showWarnToast(i18n.t("chat:chatView.nothingToExportYet"));
}

/** Put text on the clipboard; the browser refusing is an error the user hears about. */
export async function copyToClipboard(text: string): Promise<void> {
  try {
    await navigator.clipboard.writeText(text);
  } catch {
    showErrorToast(i18n.t("chat:sessionMenu.couldNotCopy"));
  }
}
