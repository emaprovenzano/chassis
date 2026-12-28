import type {
  ContentToolCallContent,
  Diff,
  SessionUpdate,
  ToolCallContent,
} from "@/globals/ts/types/DataInterfaces";

/** Text of a message or thought chunk, `null` for every other update. */
export function chunkText(update: SessionUpdate | null): string | null {
  if (!update) {
    return null;
  }
  switch (update.sessionUpdate) {
    case "user_message_chunk":
    case "agent_message_chunk":
    case "agent_thought_chunk":
      return update.content.type === "text" ? update.content.text : null;
    default:
      return null;
  }
}

/**
 * *before* with the answer chunk *event* appended, or ``null`` when *event* is not an answer chunk
 * right behind it. ACP agents stream token-sized pieces: the chat and the export both glue them
 * back together with this one rule, because each piece alone would break the Markdown (`**bold**`,
 * a list item).
 */
export function joinAnswerChunk<T extends { update: SessionUpdate | null }>(
  before: T | null | undefined,
  event: T
): T | null {
  if (
    before?.update?.sessionUpdate !== "agent_message_chunk" ||
    before.update.content.type !== "text" ||
    event.update?.sessionUpdate !== "agent_message_chunk" ||
    event.update.content.type !== "text"
  ) {
    return null;
  }
  return {
    ...before,
    update: {
      ...before.update,
      content: {
        ...before.update.content,
        text: before.update.content.text + event.update.content.text,
      },
    },
  };
}

/** Diff items of a tool call content list. */
export function diffItems(
  content: ToolCallContent[] | null | undefined
): Diff[] {
  return (content ?? []).filter((item): item is Diff => item.type === "diff");
}

/** *path* relative to *root* (the session's project folder) when it lies inside it, else as it is. */
export function relativePath(path: string, root?: string | null): string {
  if (!root) {
    return path;
  }
  const base = root.replace(/[\\/]+$/, "");
  if (path === base) {
    return ".";
  }
  return path.startsWith(`${base}/`) || path.startsWith(`${base}\\`)
    ? path.slice(base.length + 1)
    : path;
}

/** The distinct commands of a tool input: `command`, `CommandLine` and `cmd`, in order. */
export function commandTexts(input: Record<string, unknown> | null): string[] {
  if (!input) {
    return [];
  }
  const found: string[] = [];
  for (const key of ["command", "CommandLine", "cmd"]) {
    const value = input[key];
    let text = "";
    if (typeof value === "string" && value.trim()) {
      text = value;
    } else if (
      Array.isArray(value) &&
      value.length > 0 &&
      value.every((piece) => typeof piece === "string")
    ) {
      text = value.join(" ");
    }
    if (text && !found.includes(text)) {
      found.push(text);
    }
  }
  return found;
}

/** The folders a tool input runs in, other than the project's own (`cwd`, `Cwd`, `workdir`). */
export function commandFolders(
  input: Record<string, unknown> | null,
  root?: string
): string[] {
  const named = ["cwd", "Cwd", "workdir"]
    .map((key) => input?.[key])
    .filter((value): value is string => typeof value === "string")
    .map((value) => relativePath(value, root))
    .filter((value) => value !== "" && value !== ".");
  return [...new Set(named)];
}

/** The command of a tool input: its first one, as the backend reads them. */
export function commandText(input: Record<string, unknown> | null): string {
  return commandTexts(input)[0] ?? "";
}

/** *text* with hidden characters shown as `\u{hex}`, except newline and tab. */
export function visibleText(text: string): string {
  return text.replace(/[\p{Cc}\p{Cf}\u2028\u2029]/gu, (char) =>
    char === "\n" || char === "\t"
      ? char
      : `\\u{${(char.codePointAt(0) ?? 0).toString(16)}}`
  );
}

/** Text of the `content` items of a tool call content list. */
export function contentText(
  content: ToolCallContent[] | null | undefined
): string {
  return (content ?? [])
    .filter((item): item is ContentToolCallContent => item.type === "content")
    .map((item) => (item.content.type === "text" ? item.content.text : ""))
    .join("\n");
}

/** *text* without one enclosing Markdown fence (a first line of ``` plus an optional language, a last line of ```); other text as it is. */
export function stripOutputFence(text: string): string {
  const match = text.match(/^```[^\n`]*\n([\s\S]*?)\n?```\s*$/);
  return match ? match[1] : text;
}
