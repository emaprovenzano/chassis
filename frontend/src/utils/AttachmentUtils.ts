export const INLINE_IMAGE_MIMES = new Set([
  "image/png",
  "image/jpeg",
  "image/gif",
  "image/webp",
]);

/** Whether the server sends this type inline and the model may receive it as an image (D4). */
export function isInlineImage(mime?: string | null): boolean {
  return !!mime && INLINE_IMAGE_MIMES.has(mime);
}

const UNITS = ["B", "KB", "MB", "GB"];

/** A file size in a short readable form. */
export function formatAttachmentSize(bytes: number): string {
  let value = Math.max(0, bytes);
  let unit = 0;
  while (value >= 1024 && unit < UNITS.length - 1) {
    value /= 1024;
    unit += 1;
  }
  if (unit === 0) {
    return `${Math.round(value)} B`;
  }
  const rounded = value >= 10 ? value.toFixed(0) : value.toFixed(1);
  return `${rounded.replace(/\.0$/, "")} ${UNITS[unit]}`;
}

export type AttachmentIconKind =
  "image" | "pdf" | "video" | "audio" | "zip" | "code" | "text" | "file";

const CODE_EXTENSIONS = new Set([
  "c",
  "cc",
  "cpp",
  "css",
  "go",
  "h",
  "hpp",
  "html",
  "java",
  "js",
  "json",
  "jsx",
  "kt",
  "php",
  "py",
  "rb",
  "rs",
  "scss",
  "sh",
  "sql",
  "swift",
  "toml",
  "ts",
  "tsx",
  "xml",
  "yaml",
  "yml",
]);
const TEXT_EXTENSIONS = new Set([
  "csv",
  "log",
  "md",
  "markdown",
  "rst",
  "text",
  "txt",
]);
const ARCHIVE_EXTENSIONS = new Set([
  "7z",
  "bz2",
  "gz",
  "rar",
  "tar",
  "tgz",
  "xz",
  "zip",
]);

/** The icon a file gets: from its type, else from its extension. */
export function attachmentIconKind(
  name: string,
  mime?: string | null
): AttachmentIconKind {
  const type = (mime ?? "").toLowerCase();
  if (type.startsWith("image/")) {
    return "image";
  }
  if (type === "application/pdf") {
    return "pdf";
  }
  if (type.startsWith("video/")) {
    return "video";
  }
  if (type.startsWith("audio/")) {
    return "audio";
  }
  if (type.includes("zip") || type.includes("compressed")) {
    return "zip";
  }
  if (type.startsWith("text/")) {
    return "text";
  }
  const extension = name.includes(".")
    ? (name.split(".").at(-1)?.toLowerCase() ?? "")
    : "";
  if (extension === "pdf") {
    return "pdf";
  }
  if (
    ["png", "jpg", "jpeg", "gif", "webp", "svg", "bmp", "ico"].includes(
      extension
    )
  ) {
    return "image";
  }
  if (["mp4", "mov", "mkv", "webm", "avi"].includes(extension)) {
    return "video";
  }
  if (["mp3", "wav", "ogg", "flac", "m4a"].includes(extension)) {
    return "audio";
  }
  if (ARCHIVE_EXTENSIONS.has(extension)) {
    return "zip";
  }
  if (CODE_EXTENSIONS.has(extension)) {
    return "code";
  }
  if (TEXT_EXTENSIONS.has(extension)) {
    return "text";
  }
  return "file";
}
