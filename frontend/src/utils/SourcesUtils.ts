import type { MemoryFileInfo } from "@/globals/ts/types/DataInterfaces";
import type { PaletteSource } from "./PaletteUtils";
import i18n from "@/libs/lang/i18n";

/** The "Files" source: paths known from the expanded tree and the shallow crawl. */
export function buildFileSource(
  paths: string[],
  onOpen: (path: string) => void
): PaletteSource {
  return {
    id: "files",
    label: i18n.t("common:general.files"),
    items: paths.map((path) => ({
      id: path,
      title: path.split("/").at(-1) ?? path,
      subtitle: path,
      recentKey: `file:${path}`,
      searchText: path,
      onOpen: () => onOpen(path),
    })),
  };
}

/** The "Memory" source: name + description of each memory file. */
export function buildMemorySource(
  files: MemoryFileInfo[],
  onOpen: (path: string) => void
): PaletteSource {
  return {
    id: "memory",
    label: i18n.t("common:general.memory"),
    items: files.map((file) => ({
      id: file.path,
      title: file.name,
      subtitle: file.description,
      recentKey: `memory:${file.path}`,
      searchText: [
        file.name,
        file.description,
        file.path,
        ...file.aliases,
      ].join(" "),
      onOpen: () => onOpen(file.path),
    })),
  };
}
