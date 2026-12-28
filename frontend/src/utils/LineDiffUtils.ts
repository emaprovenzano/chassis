import { structuredPatch } from "diff";

export type DiffRowKind = "context" | "add" | "del";

export interface DiffRow {
  kind: DiffRowKind;
  oldLine: number | null;
  newLine: number | null;
  sign: "" | "+" | "-";
  text: string;
}

export interface DiffHunk {
  header: string;
  rows: DiffRow[];
}

export interface DiffStats {
  added: number;
  removed: number;
}

const NO_NEWLINE = "\\ No newline at end of file";

/**
 * Compute line-numbered hunks for an Edit/Write card from the tool's
 * ``old_string``/``new_string``. Line numbers are relative to the fragment,
 * which is all the event carries.
 */
export function computeLineDiff(
  oldText: string,
  newText: string,
  context = 3
): DiffHunk[] {
  if (oldText === newText) {
    return [];
  }
  // jsdiff compares raw lines including their newline; without a trailing
  // newline the last line would always look changed, so normalize both sides.
  const oldNorm =
    oldText === "" || oldText.endsWith("\n") ? oldText : `${oldText}\n`;
  const newNorm =
    newText === "" || newText.endsWith("\n") ? newText : `${newText}\n`;
  const patch = structuredPatch("old", "new", oldNorm, newNorm, "", "", {
    context,
  });
  return patch.hunks.map((hunk) => {
    let oldLine = hunk.oldStart;
    let newLine = hunk.newStart;
    const rows: DiffRow[] = [];

    for (const line of hunk.lines) {
      if (line === NO_NEWLINE) {
        continue;
      }
      const sign = line.charAt(0);
      const text = line.slice(1);
      if (sign === "+") {
        rows.push({ kind: "add", oldLine: null, newLine, sign: "+", text });
        newLine += 1;
      } else if (sign === "-") {
        rows.push({ kind: "del", oldLine, newLine: null, sign: "-", text });
        oldLine += 1;
      } else {
        rows.push({ kind: "context", oldLine, newLine, sign: "", text });
        oldLine += 1;
        newLine += 1;
      }
    }

    return {
      header: `@@ -${hunk.oldStart},${hunk.oldLines} +${hunk.newStart},${hunk.newLines} @@`,
      rows,
    };
  });
}

export function diffStats(oldText: string, newText: string): DiffStats {
  const stats: DiffStats = { added: 0, removed: 0 };
  for (const hunk of computeLineDiff(oldText, newText)) {
    for (const row of hunk.rows) {
      if (row.kind === "add") {
        stats.added += 1;
      } else if (row.kind === "del") {
        stats.removed += 1;
      }
    }
  }
  return stats;
}

/** The `+added −removed` of several edits together; null when there are none. */
export function totalStats(
  parts: { oldText?: string | null; newText: string }[]
): DiffStats | null {
  if (parts.length === 0) {
    return null;
  }
  return parts.reduce<DiffStats>(
    (sum, part) => {
      const stats = diffStats(part.oldText ?? "", part.newText);
      return {
        added: sum.added + stats.added,
        removed: sum.removed + stats.removed,
      };
    },
    { added: 0, removed: 0 }
  );
}
