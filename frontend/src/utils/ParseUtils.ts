export type DiffLineKind = "add" | "del" | "ctx" | "hunk" | "note";

export interface DiffLine {
  kind: DiffLineKind;
  text: string;
}

export interface DiffFile {
  path: string;
  lines: DiffLine[];
}

const HEADER = /^diff --git a\/(.+?) b\/(.+)$/;

/** Split a ``git diff`` into per-file sections with classified lines. */
export function parseDiff(text: string): DiffFile[] {
  const files: DiffFile[] = [];
  let current: DiffFile | null = null;
  let inHunk = false;
  for (const line of text.split("\n")) {
    const header = HEADER.exec(line);
    if (header) {
      current = { path: header[2], lines: [] };
      files.push(current);
      inHunk = false;
      continue;
    }
    if (!current) {
      continue;
    }
    if (line.startsWith("@@")) {
      inHunk = true;
      current.lines.push({ kind: "hunk", text: line });
    } else if (!inHunk) {
      if (
        line.startsWith("Binary files") ||
        line.startsWith("rename ") ||
        line.startsWith("new file") ||
        line.startsWith("deleted file")
      ) {
        current.lines.push({ kind: "note", text: line });
      }
    } else if (line.startsWith("+")) {
      current.lines.push({ kind: "add", text: line.slice(1) });
    } else if (line.startsWith("-")) {
      current.lines.push({ kind: "del", text: line.slice(1) });
    } else if (line.startsWith("\\")) {
      current.lines.push({ kind: "note", text: line });
    } else if (line !== "" || current.lines.length > 0) {
      current.lines.push({
        kind: "ctx",
        text: line.startsWith(" ") ? line.slice(1) : line,
      });
    }
  }
  for (const file of files) {
    while (
      file.lines.at(-1)?.kind === "ctx" &&
      file.lines.at(-1)?.text === ""
    ) {
      file.lines.pop();
    }
  }
  return files;
}
