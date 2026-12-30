import "./WorkbenchPage.scss";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { currentProjectId } from "@/services/RouteService";
import { tellShell } from "@/services/RouteService";
import { useProjects } from "@/hooks/useProjects";
import { useProjectInfo } from "@/hooks/useProjectInfo";
import { Stack } from "@phosphor-icons/react";
import ProjectSwitcher from "@/components/project/projectSwitcher/ProjectSwitcher";
import { buildProjectSource } from "@/services/ProjectsService";
import { ComposerSourcesProvider } from "@/contexts/ComposerSourcesContext";
import { ReposProvider } from "@/contexts/ReposContext";
import { knownFilePaths } from "@/utils/TreeUtils";
import { useFileTree } from "@/hooks/useFileTree";
import CenterPanel from "@/components/globals/centerPanel/CenterPanel";
import Resizer from "@/components/globals/resizer/Resizer";
import { usePanelOpen } from "@/hooks/usePanelOpen";
import MobileNav from "@/components/globals/mobileNav/MobileNav";
import RightPanel from "@/components/globals/rightPanel/RightPanel";
import RepoDiffView from "@/components/diff/repoDiffView/RepoDiffView";
import Sidebar from "@/components/globals/sidebar/Sidebar";
import TopBar, { type BackendStatus } from "@/components/globals/topBar/TopBar";
import { usePanelWidth } from "@/hooks/usePanelWidth";
import { usePhone } from "@/hooks/usePhone";
import { useServerWatch } from "@/hooks/useServerWatch";
import { useAppNavigation } from "@/hooks/useAppNavigation";
import { type UiLocation } from "@/utils/UrlStateUtils";
import type { ShellMessage } from "@/globals/ts/types/DataInterfaces";
import { useTheme } from "@/hooks/useTheme";
import { useMemoryIndex } from "@/hooks/useMemoryIndex";
import MemoryPanel, {
  type MemoryView,
} from "@/components/memory/memoryPanel/MemoryPanel";
import ChannelsModal from "@/components/sessions/channelsModal/ChannelsModal";
import QuickPalette from "@/components/search/quickPalette/QuickPalette";
import { buildFileSource, buildMemorySource } from "@/utils/SourcesUtils";
import { recordOpened } from "@/services/RecentsService";
import {
  DEFAULT_CONNECTION_COLORS,
  ConnectionColorsProvider,
} from "@/contexts/ConnectionColorsContext";
import { ModelLabelsProvider } from "@/contexts/ModelLabelsContext";
import { mergeResumed } from "@/services/RunsExternalService";
import { needsYouRuns } from "@/services/RunsTiersService";
import { forgetRuns, updateRun } from "@/services/RunsService";
import { announceHarnessUpdates } from "@/services/HarnessUpdatesService";
import { useReadTracking } from "@/hooks/useReadTracking";
import { useConnections } from "@/hooks/useConnections";
import { useUpdatesVersion } from "@/hooks/useUpdatesVersion";
import { useRuns } from "@/hooks/useRuns";
import { useChannels } from "@/hooks/useChannels";
import { homeBranch } from "@/utils/EyebrowUtils";
import SettingsView, {
  type SettingsSectionId,
} from "@/components/settings/settingsView/SettingsView";
import StartTodoDialog from "@/components/todo/startTodoDialog/StartTodoDialog";
import { TodoProvider, type TodoApi } from "@/contexts/TodoContext";
import { useTodos } from "@/hooks/useTodos";
import type { TodoItem } from "@/globals/ts/types/DataInterfaces";
import { useSettings } from "@/hooks/useSettings";
import { useTranslation } from "react-i18next";
import { useComposerSourcesState } from "@/hooks/useComposerSourcesState";
import HomeScreen from "@/components/home/homeScreen/HomeScreen";
import OfflineDialog from "@/components/globals/offlineDialog/OfflineDialog";
import StartingSession from "@/components/home/startingSession/StartingSession";
import {
  StartingSessionProvider,
  type StartingSessionState,
} from "@/contexts/StartingSessionContext";
import { withViewTransition } from "@/utils/ViewTransitionUtils";

/**
 * The workbench of one project. Where it is comes from the URL alone (`location`, parsed by the
 * router): every change is a `navigate`, so reload, Back/Forward and shared links cannot disagree
 * with what is on screen.
 */
function WorkbenchPage({ location }: { location: UiLocation }) {
  const { t } = useTranslation("globals");
  useTranslation(); // re-render the whole tree when the interface language changes
  const {
    board: todoBoard,
    error: todoError,
    refresh: refreshTodos,
  } = useTodos();
  const {
    go,
    pane,
    setPane,
    openViewer,
    closeViewer,
    openRun,
    openOrchestrator,
    openSubShell,
  } = useAppNavigation(location);
  const activeTab = location.tab;
  const viewer = location.viewer;
  const recapOpen = location.recap;
  const backToRecap = location.backToRecap;
  /** The diff modal: closed, or open on a repo and branch (none: the first repo's working tree). */
  const [diff, setDiff] = useState<{ repo?: string; head?: string } | null>(
    null
  );
  const startTarget = location.todoStart;
  const selectedId = location.runId;
  const [paletteOpen, setPaletteOpen] = useState(false);
  const [sidebarWidth, setSidebarWidth] = usePanelWidth(
    "chassis.sidebarWidth",
    320,
    260,
    520
  );
  const [sidebarOpen, setSidebarOpen] = usePanelOpen("chassis.sidebarOpen");
  const [rightPanelWidth, setRightPanelWidth] = usePanelWidth(
    "chassis.rightPanelWidth",
    460,
    300,
    620
  );
  const { theme, setTheme } = useTheme();
  // The session being started: its page opens at once, before the first answer.
  const [starting, setStarting] = useState<StartingSessionState | null>(null);
  // One number per start: the view transition runs its callback a frame later, after a refusal
  // that arrived at once may already have cleared the page.
  const startAttempt = useRef(0);
  const failedAttempt = useRef(0);
  /**
   * The page of a session that is starting, until its own route shows it: one value
   * for `home` and `homeTitle`, so the new-session form never flashes in between.
   */
  const startingPage =
    starting !== null &&
    starting.done !== true &&
    (starting.runId === null || starting.runId !== selectedId)
      ? starting
      : null;
  const [startError, setStartError] = useState<string | null>(null);
  const { offline, unauthorized, online } = useServerWatch();
  const phone = usePhone();
  const projectsLive = useProjects();
  const {
    projectName,
    projectLayout,
    rootName,
    projectRoot,
    userName,
    setUserName,
  } = useProjectInfo(projectsLive.totalNeedsYou);
  const projectTrusted =
    projectsLive.projects.find((project) => project.id === currentProjectId())
      ?.trusted !== false;
  const {
    runs,
    loading: runsLoading,
    fetchedAt,
    upsertRun,
    refresh: refreshRuns,
    error: runsError,
  } = useRuns();
  const {
    channels,
    projectChannels,
    refresh: refreshChannels,
  } = useChannels(fetchedAt);
  const pausedChannels = useMemo(
    () =>
      [...channels, ...projectChannels].filter(
        (channel) => channel.status === "paused"
      ).length,
    [channels, projectChannels]
  );
  const selectedRun = runs.find((run) => run.run_id === selectedId) ?? null;
  const {
    connections,
    loading: connectionsLoading,
    error: connectionsError,
    refresh: refreshConnections,
  } = useConnections();
  const { settings, setSettings } = useSettings();
  const [todoDialog, setTodoDialog] = useState<TodoItem | null>(null);
  const [settingsOpen, setSettingsOpen] = useState(false);
  /** The section Settings opens on (the sidebar's usage line asks for Usage). */
  const [settingsSection, setSettingsSection] =
    useState<SettingsSectionId>("general");
  /** A connection the update toast asks Settings to open. */
  const [settingsConnection, setSettingsConnection] = useState<string | null>(
    null
  );
  /** Grows with each update toast opened: Settings starts again on that connection, even if open. */
  const [settingsRequest, setSettingsRequest] = useState(0);
  /**
   * The update check's version: the toast runs at load and again when a check stores an answer,
   * and the per-version `safeStorage` key keeps it to one toast per version.
   */
  const updatesVersion = useUpdatesVersion();
  /** The answer already announced: the load itself, then each version a check stores. */
  const announcedUpdates = useRef<number | "load" | undefined>(undefined);
  useEffect(() => {
    if (connectionsLoading) {
      return;
    }
    const answer = updatesVersion ?? "load";
    if (announcedUpdates.current === answer) {
      return;
    }
    announcedUpdates.current = answer;
    void announceHarnessUpdates(connections, (connectionId) => {
      setSettingsSection("providers");
      setSettingsConnection(connectionId);
      setSettingsRequest((value) => value + 1);
      setSettingsOpen(true);
    });
  }, [connections, connectionsLoading, updatesVersion]);
  /** The memory modal: closed, or open on a section (`undefined`: the last one used). */
  const [memory, setMemory] = useState<{ view?: MemoryView } | null>(null);
  const [channelsOpen, setChannelsOpen] = useState(false);
  const openMemory = useCallback(
    (view?: MemoryView) => setMemory({ view }),
    []
  );
  const openProposals = useCallback(() => openMemory("queue"), [openMemory]);
  const fileTree = useFileTree();
  const { reload: reloadFiles } = fileTree;
  // The explorer reloads when the Files view is shown again and when a turn ends.
  const anyRunning = runs.some((run) => run.effective_status === "running");
  const wasRunning = useRef(anyRunning);
  useEffect(() => {
    if (wasRunning.current && !anyRunning) {
      void reloadFiles();
    }
    wasRunning.current = anyRunning;
  }, [anyRunning, reloadFiles]);
  useEffect(() => {
    if (activeTab === "files") {
      void reloadFiles();
    }
  }, [activeTab, reloadFiles]);
  const memoryIndex = useMemoryIndex();
  /** Notes waiting for the user: the project's queue plus the user memory's proposals. */
  const memoryProposals =
    memoryIndex.queuePending +
    Math.max(projectsLive.userProposals, memoryIndex.userPending);
  // The dot in the rail and the phone top bar follow the live connection, not the first fetch.
  const status: BackendStatus = offline
    ? "offline"
    : online
      ? "online"
      : "loading";
  const composerSources = useComposerSourcesState();
  const connectionColors = useMemo(
    () => ({
      ...DEFAULT_CONNECTION_COLORS,
      ...settings?.appearance?.connection_colors,
    }),
    [settings]
  );

  const modelLabels = useMemo(
    () =>
      Object.fromEntries(
        connections.map((connection) => [
          connection.id,
          connection.model_labels ?? {},
        ])
      ),
    [connections]
  );

  useReadTracking(runs, selectedRun);

  const { crawl } = fileTree;
  useEffect(() => {
    if (paletteOpen) {
      crawl();
    }
  }, [paletteOpen, crawl]);

  const filePaths = useMemo(
    () => knownFilePaths(fileTree.state.children),
    [fileTree.state.children]
  );
  const extraSources = useMemo(
    () => [
      buildFileSource(filePaths, (path) => openViewer("file", path)),
      buildMemorySource(memoryIndex.files, (path) =>
        openViewer("memory", path)
      ),
      buildProjectSource(
        projectsLive.projects,
        projectsLive.live,
        currentProjectId()
      ),
    ],
    [
      filePaths,
      memoryIndex.files,
      openViewer,
      projectsLive.projects,
      projectsLive.live,
    ]
  );

  const todoApi = useMemo<TodoApi>(
    () => ({
      board: todoBoard,
      error: todoError,
      refresh: refreshTodos,
      openTodo: () => {
        refreshTodos();
        openMemory("todo");
      },
      startFromTodo: (todo) => {
        setMemory(null);
        setTodoDialog(todo);
      },
      openRun: (runId) => {
        setMemory(null);
        openRun(runId);
      },
      todoForRun: (runId) =>
        todoBoard
          ? ([...todoBoard.doing, ...todoBoard.next, ...todoBoard.done].find(
              (todo) => todo.sessions.includes(runId)
            ) ?? null)
          : null,
    }),
    [todoBoard, todoError, refreshTodos, openMemory, openRun, setTodoDialog]
  );

  useEffect(() => {
    function handleKeyDown(event: KeyboardEvent) {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        setPaletteOpen((open) => !open);
      }
    }
    // The search button of the shell's tab bar asks the open project for its palette.
    function handleMessage(event: MessageEvent) {
      const data = event.data as ShellMessage | undefined;
      if (event.origin === window.location.origin && data?.t === "search") {
        setPaletteOpen(true);
      }
    }
    document.addEventListener("keydown", handleKeyDown);
    window.addEventListener("message", handleMessage);
    return () => {
      document.removeEventListener("keydown", handleKeyDown);
      window.removeEventListener("message", handleMessage);
    };
  }, []);

  const needsYouCount = useMemo(
    () => needsYouRuns(mergeResumed(runs)).length,
    [runs]
  );
  function openMemorySettings() {
    setSettingsSection("memory");
    setSettingsConnection(null);
    setSettingsOpen(true);
  }
  const homeForm = (
    <HomeScreen
      selectedId={selectedId}
      runsLoading={runsLoading}
      startTarget={startTarget}
      todoBoard={todoBoard}
      todoError={todoError}
      refreshTodos={refreshTodos}
      projectName={projectName}
      layout={projectLayout}
      userName={userName}
      branch={homeBranch(fileTree.repos)}
      needsYou={needsYouCount}
      connections={connections}
      connectionsLoading={connectionsLoading}
      trusted={projectTrusted}
      startError={startError}
      onStarting={({ text, agent, connection, attachments }) => {
        const attempt = ++startAttempt.current;
        withViewTransition(() => {
          if (failedAttempt.current === attempt) {
            return;
          }
          setStartError(null);
          setStarting({
            runId: null,
            text,
            attachments,
            agent,
            connection,
            stage: "agent",
          });
        });
      }}
      onCreated={(run) => {
        // Nothing visible changes here: the starting page stays until the route shows the run.
        upsertRun(run);
        setStarting((current) =>
          current
            ? { ...current, runId: run.run_id, stage: "waiting" }
            : current
        );
        openRun(run.run_id);
        void refreshRuns();
      }}
      onStarted={() =>
        setStarting((current) =>
          current ? { ...current, done: true } : current
        )
      }
      onStartFailed={(message) => {
        // The server threw the session away: home again, with the message kept.
        failedAttempt.current = startAttempt.current;
        setStarting(null);
        setStartError(message);
        go({ runId: null });
        void refreshRuns();
      }}
      onCancelTodo={() => go({ todoStart: null })}
      onAddRemote={openMemorySettings}
    />
  );
  function handleDeleted(runIds: string[]) {
    forgetRuns(runIds);
    if (selectedId && runIds.includes(selectedId)) {
      go({ runId: null });
      setPane("list");
    }
  }

  return (
    <ConnectionColorsProvider value={connectionColors}>
      <ModelLabelsProvider value={modelLabels}>
        <ComposerSourcesProvider value={composerSources}>
          <TodoProvider value={todoApi}>
            <ReposProvider value={fileTree.repos}>
              <StartingSessionProvider value={starting}>
                <div className="app-shell" data-v={pane}>
                  {phone && (
                    <TopBar
                      projectName={projectName}
                      proposals={memoryProposals}
                      onOpenProposals={openProposals}
                      wrapBrand={(brand) => (
                        <ProjectSwitcher
                          current={currentProjectId()}
                          projects={projectsLive.projects}
                          live={projectsLive.live}
                        >
                          {brand}
                        </ProjectSwitcher>
                      )}
                      status={status}
                      onOpenSearch={() => setPaletteOpen(true)}
                      settingsOpen={settingsOpen}
                      onToggleSettings={() => {
                        setSettingsSection("general");
                        setSettingsConnection(null);
                        setSettingsOpen((open) => !open);
                      }}
                    />
                  )}
                  <div
                    className="app-body"
                    onClick={(event) => {
                      // Phone: the scrim beside an open drawer closes it.
                      if (
                        event.target === event.currentTarget &&
                        pane !== "main"
                      ) {
                        setPane("main");
                      }
                    }}
                  >
                    <Sidebar
                      header={
                        <ProjectSwitcher
                          current={currentProjectId()}
                          projects={projectsLive.projects}
                          live={projectsLive.live}
                        >
                          <Stack
                            className="ic logo"
                            weight="fill"
                            aria-hidden="true"
                          />
                          <span className="pn">{projectName}</span>
                        </ProjectSwitcher>
                      }
                      width={sidebarWidth}
                      collapsed={!sidebarOpen}
                      onToggleCollapsed={() => setSidebarOpen(!sidebarOpen)}
                      needsYou={needsYouCount}
                      onOpenUsage={() => {
                        setSettingsSection("usage");
                        setSettingsConnection(null);
                        setSettingsOpen(true);
                      }}
                      startingConnection={startingPage?.connection}
                      proposals={memoryProposals}
                      pausedChannels={pausedChannels}
                      onOpenChannels={() => setChannelsOpen(true)}
                      onOpenMemory={() =>
                        openMemory(memoryProposals > 0 ? "queue" : undefined)
                      }
                      onOpenSettings={() => {
                        setSettingsSection("general");
                        setSettingsConnection(null);
                        setSettingsOpen(true);
                      }}
                      activeTab={activeTab}
                      onSelectTab={(tab) => go({ tab })}
                      sessions={{
                        runs,
                        loading: runsLoading,
                        fetchedAt,
                        selectedId,
                        onSelectRun: (runId: string) => {
                          setSettingsOpen(false);
                          recordOpened(`run:${runId}`);
                          go({ runId, recap: false, backToRecap: false });
                          setPane("main");
                        },
                        error: runsError,
                        connections,
                        connectionsLoading,
                        connectionsError,
                        idleClose: settings?.idle_close_s,
                        onSessionCreated: (run) => {
                          upsertRun(run);
                          openRun(run.run_id);
                        },
                        onNewSession: () => {
                          setSettingsOpen(false);
                          go({
                            runId: null,
                            viewer: null,
                            recap: false,
                            backToRecap: false,
                            todoStart: null,
                          });
                          setPane("main");
                        },
                        onRefreshRuns: refreshRuns,
                        onOpenDiff: (repo: string, branch: string) =>
                          setDiff({ repo, head: branch }),
                        onDeleted: handleDeleted,
                        onShowRecap: () => {
                          setSettingsOpen(false);
                          go({ viewer: null, backToRecap: false, recap: true });
                          setPane("main");
                        },
                        channels,
                      }}
                      files={{
                        tree: fileTree,
                        selectedPath:
                          viewer?.kind === "file" ? viewer.path : null,
                        onOpenFile: (path) => openViewer("file", path),
                      }}
                    />
                    {sidebarOpen && (
                      <Resizer
                        width={sidebarWidth}
                        min={260}
                        max={520}
                        label={t("workbenchPage.resizeSidebar")}
                        onChange={setSidebarWidth}
                      />
                    )}
                    <CenterPanel
                      rootName={rootName}
                      projectRoot={projectRoot}
                      sidePanelOpen={viewer !== null}
                      onOpenDiff={(repo, head) => setDiff({ repo, head })}
                      run={selectedRun}
                      runs={runs}
                      connections={connections}
                      trusted={projectTrusted}
                      onOpenRun={openRun}
                      onSessionClosed={() => go({ runId: null })}
                      onContinued={(run) => {
                        upsertRun(run);
                        openRun(run.run_id);
                        void refreshRuns();
                      }}
                      onChannelsChanged={refreshChannels}
                      onSummary={updateRun}
                      recapOpen={recapOpen}
                      onCloseRecap={() => go({ recap: false })}
                      onDeleted={handleDeleted}
                      onRefreshRuns={refreshRuns}
                      onOpenOrchestrator={openOrchestrator}
                      onOpenSubShell={openSubShell}
                      onReopened={(run) => {
                        upsertRun(run);
                        void refreshRuns();
                      }}
                      home={
                        startingPage ? (
                          <StartingSession
                            text={startingPage.text}
                            attachments={startingPage.attachments}
                            agent={startingPage.agent}
                            stage={startingPage.stage}
                          />
                        ) : (
                          homeForm
                        )
                      }
                      homeTitle={startingPage?.text}
                      onBackToRecap={
                        backToRecap
                          ? () => {
                              go({ backToRecap: false, recap: true });
                            }
                          : undefined
                      }
                    />
                    {viewer && (
                      <>
                        <Resizer
                          width={rightPanelWidth}
                          min={300}
                          max={620}
                          invert
                          label={t("workbenchPage.resizeRightPanel")}
                          onChange={setRightPanelWidth}
                        />
                        <RightPanel
                          width={rightPanelWidth}
                          viewer={viewer}
                          onClose={closeViewer}
                        />
                      </>
                    )}
                  </div>
                  <MobileNav
                    pane={pane}
                    onPane={setPane}
                    badge={needsYouCount}
                  />
                  {settingsOpen && (
                    <SettingsView
                      key={settingsRequest}
                      initialSection={settingsSection}
                      initialConnection={settingsConnection}
                      settings={settings}
                      connections={connections}
                      onSaved={setSettings}
                      onConnectionsChanged={refreshConnections}
                      onAppearanceSaved={() => {
                        // The badge colour of this project comes from GET /api/projects: re-read it here and
                        // ask the shell to re-read its own list, so the tab strip follows at once.
                        projectsLive.refresh();
                        tellShell({ chassis: true, t: "projects" });
                      }}
                      onClose={() => {
                        setSettingsOpen(false);
                        setSettingsConnection(null);
                      }}
                      theme={theme}
                      onSetTheme={setTheme}
                      userName={userName}
                      projectName={projectName}
                      onUserName={setUserName}
                    />
                  )}
                  {diff && (
                    <RepoDiffView
                      repo={diff.repo}
                      head={diff.head}
                      rootName={rootName}
                      onClose={() => setDiff(null)}
                    />
                  )}
                  {channelsOpen && (
                    <ChannelsModal
                      channels={channels}
                      projectChannels={projectChannels}
                      runs={runs}
                      onRefreshChannels={refreshChannels}
                      onOpenRun={openRun}
                      onClose={() => setChannelsOpen(false)}
                    />
                  )}
                  {memory && (
                    <MemoryPanel
                      initialView={memory.view}
                      files={memoryIndex.files}
                      error={memoryIndex.error}
                      selectedPath={
                        viewer?.kind === "memory" ? viewer.path : null
                      }
                      onOpenMemory={(path) => {
                        setMemory(null);
                        openViewer("memory", path);
                      }}
                      onRefresh={memoryIndex.refresh}
                      onAddRemote={() => {
                        setMemory(null);
                        openMemorySettings();
                      }}
                      onClose={() => setMemory(null)}
                    />
                  )}
                  {(offline || unauthorized) && (
                    <OfflineDialog offline={offline} />
                  )}
                  {todoDialog && (
                    <StartTodoDialog
                      todo={todoDialog}
                      connections={connections}
                      onCancel={() => setTodoDialog(null)}
                      onConfirm={(start) => {
                        setTodoDialog(null);
                        go({
                          todoStart: {
                            id: todoDialog.id,
                            kind: start.kind,
                            model: start.model,
                            effort: start.effort,
                          },
                          runId: null,
                          viewer: null,
                          recap: false,
                          backToRecap: false,
                          tab: "sessions",
                        });
                        setPane("main");
                      }}
                    />
                  )}
                  {paletteOpen && (
                    <QuickPalette
                      runs={runs}
                      extraSources={extraSources}
                      onOpenRun={openRun}
                      onClose={() => setPaletteOpen(false)}
                    />
                  )}
                </div>
              </StartingSessionProvider>
            </ReposProvider>
          </TodoProvider>
        </ComposerSourcesProvider>
      </ModelLabelsProvider>
    </ConnectionColorsProvider>
  );
}

export default WorkbenchPage;
