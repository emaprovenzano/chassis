import type { Icon } from "@phosphor-icons/react";
import {
  Check,
  Database,
  Desktop,
  FolderSimple,
  Gauge,
  GitBranch,
  Plugs,
  Robot,
  UserCircle,
} from "@phosphor-icons/react";

/** The sections of the Settings modal, in two groups. */
export type SettingsSectionId =
  | "general"
  | "providers"
  | "agents"
  | "memory"
  | "usage"
  | "server"
  | "project"
  | "git"
  | "checks";

export interface SettingsSection {
  id: SettingsSectionId;
  /** Name in the section list and the title of the open section. */
  label: string;
  /** The one line under the title: what the section is. */
  blurb: string;
  icon: Icon;
}

/** App settings apply to every project (the user's config.toml); Project ones to this project only. */
export const GROUPS: ReadonlyArray<{
  id: "app" | "project";
  label: string;
  sections: ReadonlyArray<SettingsSection>;
}> = [
  {
    id: "app",
    label: "settings:settingsSections.app",
    sections: [
      {
        id: "general",
        label: "settings:settingsSections.general",
        blurb: "settings:settingsSections.generalBlurb",
        icon: UserCircle,
      },
      {
        id: "providers",
        label: "settings:settingsSections.connections",
        blurb: "settings:settingsSections.connectionsBlurb",
        icon: Plugs,
      },
      {
        id: "agents",
        label: "settings:settingsSections.agents",
        blurb: "settings:settingsSections.agentsBlurb",
        icon: Robot,
      },
      {
        id: "memory",
        label: "settings:settingsSections.memory",
        blurb: "settings:settingsSections.memoryBlurb",
        icon: Database,
      },
      {
        id: "usage",
        label: "settings:settingsSections.usage",
        blurb: "settings:settingsSections.usageBlurb",
        icon: Gauge,
      },
      {
        id: "server",
        label: "settings:settingsSections.server",
        blurb: "settings:settingsSections.serverBlurb",
        icon: Desktop,
      },
    ],
  },
  {
    id: "project",
    label: "settings:settingsSections.projectGroup",
    sections: [
      {
        id: "project",
        label: "settings:settingsSections.thisProject",
        blurb: "settings:settingsSections.thisProjectBlurb",
        icon: FolderSimple,
      },
      {
        id: "git",
        label: "settings:settingsSections.git",
        blurb: "settings:settingsSections.gitBlurb",
        icon: GitBranch,
      },
      {
        id: "checks",
        label: "settings:settingsSections.checks",
        blurb: "settings:settingsSections.checksBlurb",
        icon: Check,
      },
    ],
  },
];

export const SECTIONS = GROUPS.flatMap((group) => group.sections);
