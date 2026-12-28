/** The files a draft mentions with `@path`, limited to the paths the project knows. */
export function mentionedFiles(text: string, paths: string[]): string[] {
  const known = new Set(paths);
  const found: string[] = [];
  for (const match of text.matchAll(/@([^\s@]+)/g)) {
    const path = match[1].replace(/[.,;:)\]]+$/, "");
    if (known.has(path) && !found.includes(path)) {
      found.push(path);
    }
  }
  return found;
}

/** The draft without one mention and the space after it; the rest of the text is untouched. */
export function removeMention(text: string, path: string): string {
  const escaped = path.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  return text.replace(new RegExp(`@${escaped}[ \\t]?`), "");
}

/** The name to show on a chip: the file, not the whole path. */
export function mentionName(path: string): string {
  return path.split("/").at(-1) ?? path;
}
