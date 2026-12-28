import "./SettingsView.scss";
import { useState } from "react";

import type {
  ConnectionInfo,
  Settings,
} from "@/globals/ts/types/ResInterfaces";
import UsagePanel from "@/components/globals/usagePanel/UsagePanel";
import type { Theme } from "@/hooks/useTheme";
import { useTranslation } from "react-i18next";
import Modal from "@/components/ui/modal/Modal";
import ModalHeader from "@/components/ui/modalHeader/ModalHeader";
import AgentsSection from "@/components/settings/agentsSection/AgentsSection";
import ConventionsSection from "@/components/settings/conventionsSection/ConventionsSection";
import GeneralSection from "@/components/settings/generalSection/GeneralSection";
import MemorySection from "@/components/settings/memorySection/MemorySection";
import ProjectSection from "@/components/settings/projectSection/ProjectSection";
import ProvidersSection from "@/components/settings/providersSection/ProvidersSection";
import {
  GROUPS,
  SECTIONS,
  type SettingsSectionId,
} from "@/utils/enums/SettingsSections";
import ServerSection from "@/components/settings/serverSection/ServerSection";
import SettingsSectionFrame from "@/components/settings/settingsSectionFrame/SettingsSectionFrame";
import { useProjectSectionData } from "@/hooks/useProjectSectionData";

export type { SettingsSectionId };

export interface SettingsViewProps {
  /** The section it opens on. */
  initialSection?: SettingsSectionId;
  /** A connection to open in Provider right away (the update toast). */
  initialConnection?: string | null;
  settings: Settings | null;
  connections: ConnectionInfo[];
  onSaved: (next: Settings) => void;
  onClose: () => void;
  theme?: Theme;
  /** Called on Save only: the theme never applies before it. */
  onSetTheme?: (next: Theme) => void;
  userName?: string;
  /** The open project's name, for the title of the project group. */
  projectName?: string;
  onUserName?: (name: string) => void;
  /** A connection was added, edited or removed: refresh the list the shell holds. */
  onConnectionsChanged?: () => void;
  /** The project's own look changed: the shell re-reads the project list at once. */
  onAppearanceSaved?: () => void;
}

/**
 * Settings modal: app settings first (name, language, theme, connections, the
 * agent loop limit, the user memory, the server), then this project's own. This is the shell: the
 * list of sections and the one that is open. Each section is its own component with its own
 * drafts, so switching section drops them (nothing applies before Save).
 */
export default function SettingsView({
  initialSection = "general",
  initialConnection = null,
  settings,
  connections,
  onSaved,
  onClose,
  theme = "dark",
  onSetTheme,
  userName = "",
  projectName = "",
  onUserName,
  onConnectionsChanged,
  onAppearanceSaved,
}: SettingsViewProps) {
  const { t } = useTranslation("common");
  const [section, setSection] = useState<SettingsSectionId>(initialSection);
  /** Phone: false shows the list of sections, true the open section full screen. */
  const [detail, setDetail] = useState(false);
  // Read at once, before the user picks Progetto: the section opens at its final height.
  const projectData = useProjectSectionData();

  function openSection(id: SettingsSectionId) {
    setSection(id);
    setDetail(true);
  }

  /** The project group carries the project's name: "Project · name". */
  function groupTitle(label: string): string {
    return t(label, { name: projectName });
  }

  const open = SECTIONS.find((item) => item.id === section);

  return (
    <Modal
      variant="action"
      className="settings-modal"
      onClose={onClose}
      data-view={detail ? "detail" : "list"}
      aria-label={t("general.settings")}
    >
      <nav
        className="settings-nav"
        aria-label={t("settings:settingsView.settingsSections")}
      >
        <ModalHeader bare title={t("general.settings")} onClose={onClose} />
        {GROUPS.map((group) => (
          <div
            key={group.id}
            className="settings-group"
            role="group"
            aria-label={groupTitle(group.label)}
          >
            <h3 className="settings-group__title">{groupTitle(group.label)}</h3>
            {group.sections.map((item) => (
              <button
                key={item.id}
                type="button"
                className="settings-nav__item"
                aria-current={section === item.id ? "page" : undefined}
                onClick={() => openSection(item.id)}
              >
                <item.icon className="ic" aria-hidden="true" />
                {t(item.label)}
              </button>
            ))}
          </div>
        ))}
      </nav>
      <div className="settings-main">
        <ModalHeader
          bare
          title={t(open?.label ?? "")}
          subtitle={t(open?.blurb ?? "")}
          onBack={() => setDetail(false)}
          onClose={onClose}
        />
        {section === "general" && (
          <GeneralSection
            key="general"
            theme={theme}
            onSetTheme={onSetTheme}
            userName={userName}
            onUserName={onUserName}
          />
        )}
        {section === "providers" && (
          <ProvidersSection
            key="providers"
            connections={connections}
            settings={settings}
            focusConnection={initialConnection}
            onSaved={onSaved}
            onConnectionsChanged={onConnectionsChanged}
          />
        )}
        {section === "agents" && <AgentsSection key="agents" />}
        {section === "memory" && (
          <MemorySection key="memory" connections={connections} />
        )}
        {section === "usage" && (
          <SettingsSectionFrame>
            <UsagePanel connections={connections} />
          </SettingsSectionFrame>
        )}
        {section === "server" && <ServerSection key="server" />}
        {section === "project" && (
          <ProjectSection
            key="project"
            data={projectData}
            settings={settings}
            onSaved={onSaved}
            onAppearanceSaved={onAppearanceSaved}
            projectName={projectName}
          />
        )}
        {(section === "git" || section === "checks") && (
          <ConventionsSection key={section} kind={section} />
        )}
      </div>
    </Modal>
  );
}
