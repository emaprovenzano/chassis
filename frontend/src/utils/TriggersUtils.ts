import type { AgentCommand } from "@/globals/ts/types/DataInterfaces";

export type Trigger = {
  kind: "/" | "@";
  query: string;
  start: number;
  end: number;
};

const MAX_SUGGESTIONS = 8;

/**
 * Composer trigger at the caret: ``/query`` at the very start of the draft
 * (agent commands) or ``@query`` at the start of a word (file paths).
 */
export function detectTrigger(text: string, caret: number): Trigger | null {
  const before = text.slice(0, caret);
  const slash = /^\/([\w-]*)$/.exec(before);
  if (slash) {
    return { kind: "/", query: slash[1], start: 0, end: caret };
  }
  const at = /(?:^|\s)@([^\s@]*)$/.exec(before);
  if (at) {
    return {
      kind: "@",
      query: at[1],
      start: caret - at[1].length - 1,
      end: caret,
    };
  }
  return null;
}

/** Replace the trigger text with *replacement*; returns the new text and caret. */
export function applySuggestion(
  text: string,
  trigger: Trigger,
  replacement: string
): { text: string; caret: number } {
  const next =
    text.slice(0, trigger.start) + replacement + text.slice(trigger.end);
  return { text: next, caret: trigger.start + replacement.length };
}

/**
 * The agent's commands: a name prefix first, then a substring of the name or the description.
 * The list is complete (Claude advertises 65): the popup scrolls, and a cap would hide them.
 */
export function matchCommands(
  commands: AgentCommand[],
  query: string
): AgentCommand[] {
  const needle = query.toLowerCase();
  const score = (command: AgentCommand): number => {
    const name = command.name.toLowerCase();
    if (name.startsWith(needle)) {
      return 0;
    }
    return name.includes(needle) ||
      command.description.toLowerCase().includes(needle)
      ? 1
      : 2;
  };
  return commands
    .filter((command) => score(command) < 2)
    .sort((left, right) => score(left) - score(right));
}

/**
 * Paths whose base name starts with, or whose path contains, the query; shortest first.
 */
export function matchFiles(paths: string[], query: string): string[] {
  const needle = query.toLowerCase();
  const rank = (path: string): number => {
    const lower = path.toLowerCase();
    const base = lower.slice(lower.lastIndexOf("/") + 1);
    if (base.startsWith(needle)) {
      return 0;
    }
    if (base.includes(needle)) {
      return 1;
    }
    return lower.includes(needle) ? 2 : 3;
  };
  return paths
    .map((path) => ({ path, rank: rank(path) }))
    .filter((entry) => entry.rank < 3)
    .sort(
      (left, right) =>
        left.rank - right.rank || left.path.length - right.path.length
    )
    .slice(0, MAX_SUGGESTIONS)
    .map((entry) => entry.path);
}
