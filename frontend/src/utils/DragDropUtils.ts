/** Whether a drag carries files: its types, its file list, or a file item. */
export function hasFileDrag(
  dataTransfer: DataTransfer | null | undefined
): boolean {
  if (!dataTransfer) {
    return false;
  }
  const types = dataTransfer.types ? Array.from(dataTransfer.types) : [];
  if (types.includes("Files")) {
    return true;
  }
  if ((dataTransfer.files?.length ?? 0) > 0) {
    return true;
  }
  const items = dataTransfer.items ? Array.from(dataTransfer.items) : [];
  return items.some((item) => item.kind === "file");
}
