import type {
  FactTag,
  MemoryFileInfo,
  MemoryGroup,
} from "@/globals/ts/types/DataInterfaces";
import i18n from "@/libs/lang/i18n";

export interface MemorySection {
  id: string;
  label: string;
  files: MemoryFileInfo[];
}

const SECTIONS: ReadonlyArray<{
  id: string;
  label: string;
  groups: MemoryGroup[];
}> = [
  {
    id: "project",
    label: "Project file",
    groups: ["project"],
  },
  { id: "context", label: "Context/", groups: ["context"] },
  {
    id: "profile",
    label: i18n.t("memory:memoryGrouping.profile"),
    groups: ["profile"],
  },
  {
    id: "preferences",
    label: i18n.t("memory:memoryGrouping.preferences"),
    groups: ["preferences"],
  },
  { id: "todo", label: i18n.t("common:general.todo"), groups: ["todo"] },
  { id: "topics", label: "Topics/", groups: ["topics"] },
  { id: "areas", label: "Areas/", groups: ["areas"] },
  { id: "people", label: "People/", groups: ["people"] },
  {
    id: "inbox",
    label: i18n.t("memory:memoryGrouping.inbox"),
    groups: ["inbox"],
  },
];

/** Group memory files in design order; empty sections are dropped (the index file is not listed). */
export function groupMemoryFiles(files: MemoryFileInfo[]): MemorySection[] {
  return SECTIONS.map((section) => ({
    id: section.id,
    label:
      section.id === "project"
        ? i18n.t("common:memoryGrouping.projectFile")
        : section.label,
    files: files
      .filter((file) => section.groups.includes(file.group))
      .sort((left, right) => left.name.localeCompare(right.name)),
  })).filter((section) => section.files.length > 0);
}

/** Chip label for a provenance tag: `stated`, `accepted 2026-10-20`, `log 2026-10-20`. */
export function chipLabel(tag: FactTag): string {
  return tag.date ? `${tag.kind} ${tag.date}` : tag.kind;
}

/** Strip a leading list marker and any provenance markers still present in the text. */
export function factText(text: string): string {
  return text
    .replace(/^\s*-\s+/, "")
    .replace(/\s*\[(?:stated|accepted[^\]]*)\]/g, "")
    .replace(/\s*\(log:[^)]*\)/g, "")
    .trim();
}
