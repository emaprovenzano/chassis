import i18n from "@/libs/lang/i18n";
import type {
  ChannelEvent,
  SessionKind,
} from "@/globals/ts/types/DataInterfaces";
import type { RunSummary } from "@/globals/ts/types/ResInterfaces";
import { modelShownName } from "@/utils/ModelNameUtils";

/** A translation function (the i18next `t` or a simple mock in tests). */
export type Translate = (key: string) => string;

const defaultTranslate: Translate = (key) => i18n.t(key);

/** One side of a channel: a session, a member, or a side of a channel event. */
export interface ChannelSide {
  id?: string | null;
  title?: string | null;
  kind?: SessionKind | string | null;
  project_name?: string | null;
}

/** The role named by a session kind; between projects followed by the project name. */
export function roleLabel(
  kind: SessionKind | string | null | undefined,
  t: Translate = defaultTranslate,
  projectName?: string | null
): string {
  const role =
    kind === "reasoning"
      ? t("sessions:sessions.reasoning")
      : kind === "worker"
        ? t("common:general.worker")
        : t("chat:channelCard.session");
  return projectName ? `${role} · ${projectName}` : role;
}

function titleOf(side: string | ChannelSide | null | undefined): string {
  if (typeof side === "string") {
    return side.trim();
  }
  return (side?.title ?? "").trim();
}

/** The title of the member that did not open the channel, else the opener's title. */
export function channelTopic(
  opener: string | ChannelSide | null | undefined,
  other: string | ChannelSide | null | undefined
): string {
  return titleOf(other) || titleOf(opener);
}

/** "Lead → Worker: S-00001 — Item search". */
export function channelTitle(
  opener: ChannelSide,
  other: ChannelSide,
  t: Translate = defaultTranslate
): string {
  const openerRole = roleLabel(opener.kind, t, opener.project_name);
  const otherRole = roleLabel(other.kind, t, other.project_name);
  return `${openerRole} → ${otherRole}: ${channelTopic(opener, other)}`;
}

/** "Worker: S-00001 — Item search · deepseek-v4-flash" (the model only for a run here). */
export function memberLine(
  member: ChannelSide,
  run?: RunSummary | null,
  t: Translate = defaultTranslate
): string {
  const role = roleLabel(member.kind, t, member.project_name);
  const title = titleOf(member);
  let line = `${role}: ${title}`;
  if (run && (!member.id || run.run_id === member.id) && run.model) {
    line += ` · ${modelShownName(run.model)}`;
  }
  return line;
}

/** The opener and the other end of a channel event: a lead opens its worker's channel. */
export function eventSides(item: ChannelEvent): {
  opener: ChannelSide;
  other: ChannelSide;
} {
  const from: ChannelSide = {
    id: item.from,
    title: item.from_title,
    kind: item.from_kind,
    project_name: item.from_project,
  };
  const to: ChannelSide = {
    id: item.to,
    title: item.to_title,
    kind: item.to_kind,
    project_name: item.to_project,
  };
  if (from.kind === "worker" && to.kind !== "worker") {
    return { opener: to, other: from };
  }
  return { opener: from, other: to };
}
