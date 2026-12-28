import "./Sidebar.scss";
import type { ReactNode } from "react";
import {
  ChatsCircle,
  Folder,
  SidebarSimple,
  type Icon,
} from "@phosphor-icons/react";
import type { TabId } from "@/globals/ts/types/DataInterfaces";
import FilesPanel from "@/components/files/filesPanel/FilesPanel";
import type { FileTree } from "@/hooks/useFileTree";
import SessionsPanel, {
  type SessionsPanelProps,
} from "@/components/sessions/sessionsPanel/SessionsPanel";
import SideRail from "@/components/globals/sideRail/SideRail";
import UsageFooter from "@/components/globals/usageFooter/UsageFooter";
import { useTranslation } from "react-i18next";
import Tabs from "@/components/ui/tabs/Tabs";
import IconButton from "@/components/ui/iconButton/IconButton";

const TABS: ReadonlyArray<{ id: TabId; label: string; icon: Icon }> = [
  { id: "sessions", label: "common:general.sessions", icon: ChatsCircle },
  { id: "files", label: "common:general.files", icon: Folder },
];

interface SidebarProps {
  /** Phone drawer header: the project switcher, shown only on small screens. */
  header?: ReactNode;
  width: number;
  /** Collapsed to an icon rail (desktop); a phone drawer ignores it. */
  collapsed?: boolean;
  onToggleCollapsed?: () => void;
  /** Sessions waiting for the user: a count on the rail's sessions icon. */
  needsYou?: number;
  /** Opens the Usage section of Settings (the footer line). */
  onOpenUsage: () => void;
  /** Connection of the session that is starting, before it is in the list. */
  startingConnection?: string | null;
  /** Notes waiting in the memory queue: the count on the Memory entry. */
  proposals?: number;
  /** Channels paused and waiting for the user: the count on the Channels entry. */
  pausedChannels?: number;
  onOpenChannels: () => void;
  onOpenMemory: () => void;
  onOpenSettings: () => void;
  activeTab: TabId;
  onSelectTab: (tab: TabId) => void;
  sessions: SessionsPanelProps;
  files: {
    tree: FileTree;
    selectedPath: string | null;
    onOpenFile: (path: string) => void;
  };
}

export default function Sidebar({
  header,
  width,
  collapsed = false,
  onToggleCollapsed,
  needsYou = 0,
  onOpenUsage,
  startingConnection = null,
  proposals = 0,
  pausedChannels = 0,
  onOpenChannels,
  onOpenMemory,
  onOpenSettings,
  activeTab,
  onSelectTab,
  sessions,
  files,
}: SidebarProps) {
  const { t } = useTranslation("globals");
  return (
    <aside
      className={`sb${collapsed ? " is-collapsed" : ""}`}
      style={collapsed ? undefined : { width: `${width / 16}rem` }}
    >
      {onToggleCollapsed && (
        <SideRail
          label={t("sidebar.leftPanel")}
          open={!collapsed}
          onToggle={onToggleCollapsed}
          toggleLabel={t("sidebar.expandLeftPanel")}
          items={TABS.map((tab) => {
            const TabIcon = tab.icon;
            return {
              id: tab.id,
              label: t(tab.label),
              icon: <TabIcon className="ic" aria-hidden="true" />,
              on: activeTab === tab.id,
              badge: tab.id === "sessions" ? needsYou : undefined,
              onClick: () => {
                onSelectTab(tab.id);
                onToggleCollapsed();
              },
            };
          })}
        />
      )}
      <div className="sb-inner">
        {header && <div className="sb-switch">{header}</div>}
        <div className="sb-tabs">
          <Tabs
            label={t("sidebar.workspacePanels")}
            value={activeTab}
            onChange={onSelectTab}
            idPrefix="tab"
            panelId="sidebar-panel"
            items={TABS.map((tab) => {
              const TabIcon = tab.icon;
              return {
                id: tab.id,
                label: t(tab.label),
                icon: <TabIcon className="ic" aria-hidden="true" />,
              };
            })}
          />
          {onToggleCollapsed && (
            <IconButton
              className="sb-tabs__collapse"
              onClick={onToggleCollapsed}
              aria-label={t("sidebar.collapseLeftPanel")}
              title={t("sidebar.collapseLeftPanel")}
            >
              <SidebarSimple className="ic ic--flip" aria-hidden="true" />
            </IconButton>
          )}
        </div>
        <div
          id="sidebar-panel"
          className="sb-body"
          role="tabpanel"
          aria-labelledby={`tab-${activeTab}`}
        >
          {activeTab === "sessions" && <SessionsPanel {...sessions} />}
          {activeTab === "files" && <FilesPanel {...files} />}
        </div>
        <UsageFooter
          onOpen={onOpenUsage}
          proposals={proposals}
          pausedChannels={pausedChannels}
          onOpenChannels={onOpenChannels}
          onOpenMemory={onOpenMemory}
          onOpenSettings={onOpenSettings}
          busy={sessions.runs.some(
            (run) =>
              run.status === "running" || run.status === "waiting_approval"
          )}
          connections={sessions.connections}
          activeConnection={
            startingConnection ??
            sessions.runs.find((run) => run.run_id === sessions.selectedId)
              ?.connection
          }
        />
      </div>
    </aside>
  );
}
