import type { ToolKind, ToolView } from "@/globals/ts/types/DataInterfaces";
import i18n from "@/libs/lang/i18n";

/** The card's kind for a view type: the ACP kinds the tools UI already draws. */
const VIEW_KINDS: Record<ToolView["type"], ToolKind> = {
  subagent: "think",
  command: "execute",
  read: "read",
  edit: "edit",
  search: "search",
  fetch: "fetch",
  think: "think",
  other: "other",
};

const KIND_LABELS: Record<ToolKind, string> = {
  read: "runs:toolCard.read",
  edit: "runs:toolCard.edit",
  delete: "runs:toolCard.delete",
  move: "runs:toolCard.move",
  search: "runs:toolCard.search",
  execute: "runs:toolCard.run",
  think: "runs:toolCard.think",
  fetch: "runs:toolCard.fetch",
  switch_mode: "runs:toolCard.mode",
  other: "runs:toolCard.tool",
};

export function viewKind(view: ToolView | null | undefined): ToolKind | null {
  return view ? VIEW_KINDS[view.type] : null;
}

/** Whether the call is a subagent: the card nests its children and shows its status. */
export function isSubagentView(view: ToolView | null | undefined): boolean {
  return view?.type === "subagent";
}

/**
 * The name of the call: the type's translated verb ("Run", "Read"), and for a subagent or an
 * unknown tool the name the agent gave it (never its JSON input).
 */
export function viewLabel(
  view: ToolView | null | undefined,
  fallback: string | null
): string {
  if (!view) {
    return fallback ?? i18n.t(KIND_LABELS.other);
  }
  if (view.type === "subagent" || view.type === "other") {
    return view.label || fallback || i18n.t(KIND_LABELS.other);
  }
  return i18n.t(KIND_LABELS[VIEW_KINDS[view.type]]);
}
