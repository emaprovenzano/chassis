# frontend — inventory

What exists and must be reused. Read before creating any component, hook, service, helper or style.
When you add, rename or remove one, update this file in the same commit. Paths are under `src/`.
A component is `components/<domain>/<camelName>/<Name>.tsx` + `.scss`; hooks, API modules, services and
pure helpers sit in `hooks/`, `api/`, `services/` and `utils/` (one file per name, suffix `Api`,
`Service`, `Utils`).

## UI primitives (`components/ui/`)
| Name | Path | Use for | Variants / props |
|---|---|---|---|
| Button | `components/ui/button/Button.tsx` | every text action | `variant` primary/secondary/danger/ghost/link, `size` md/sm/tool, `grow`, `on` |
| IconButton | `components/ui/iconButton/IconButton.tsx` | icon-only action (give `aria-label`, `title`) | `on` |
| Modal | `components/ui/modal/Modal.tsx` | overlay + shell of every dialog (portal inside) | `variant` dialog/action, `onClose` (backdrop), `overlayClassName` |
| ModalHeader | `components/ui/modalHeader/ModalHeader.tsx` | title, optional back and close of a modal | `title`, `note`, `onBack`, `onClose` |
| ConfirmDialog | `components/ui/confirmDialog/ConfirmDialog.tsx` | yes/no question | `danger`, `confirmLabel`, `returnFocus` |
| Badge | `components/ui/badge/Badge.tsx` | small status or count chip | `variant`, `dot`, `pulse`, `mono`, `onClick` |
| BrandMark | `components/ui/brandMark/BrandMark.tsx` | the chassis symbol beside the brand or the Home tab | |
| Banner | `components/ui/banner/Banner.tsx` | inline notice with optional action | `variant`, `action` |
| EmptyState | `components/ui/emptyState/EmptyState.tsx` | nothing to show / loading | `tone` |
| Field | `components/ui/field/Field.tsx` | label + control row of a form (`.padd__input` fills the row) | `label`, `wrap` |
| Select | `components/ui/select/Select.tsx` | every dropdown | `options`, `value`, `onChange`, `icon`, `label` |
| ColorField | `components/ui/colorField/ColorField.tsx` | colour picker + hex field | `value`, `onChange`, `fallback` |
| ModelPicker | `components/ui/modelPicker/ModelPicker.tsx` | model list of a connection | |
| Tabs | `components/ui/tabs/Tabs.tsx` | tab bar | `variant` (segmented…) |
| Menu, AnchoredPanel | `components/ui/menu/Menu.tsx`, `components/ui/anchoredPanel/AnchoredPanel.tsx` | popup menu / panel anchored to a trigger | |
| Toast | `components/ui/toast/Toast.tsx` | page message, one optional action | |
| Tooltip | `components/ui/tooltip/Tooltip.tsx` | hover hint | `side` |
| TimelineCard | `components/ui/timelineCard/TimelineCard.tsx` | collapsible card of the thread (tool, channel, gate) | `result`, `tone`, `defaultOpen` |
| CodeBlock | `components/ui/codeBlock/CodeBlock.tsx` | preformatted text in a scrolling box (code fence, tool output, JSON) | `className` |
| Terminal | `components/ui/terminal/Terminal.tsx` | command output on the terminal background (`.terminal__dim` for the prompt) | `className` |
| CodeLines | `components/ui/codeLines/CodeLines.tsx` | region of numbered code lines (`.ln` rows: file viewer, git diff) | `aria-label` |
| BodyBlock | `components/ui/bodyBlock/BodyBlock.tsx` | block under a card header with its own top rule (diffs, terminals, nested calls) | `className` |
| SectionLabel | `components/ui/sectionLabel/SectionLabel.tsx` | heading of a group of rows (`.section-label__hint` span on the right) | `inList`, `need` |
| ListRow | `components/ui/listRow/ListRow.tsx` | row of a sidebar list (session, memory file); `.l1` first line, `.l1 .t` title | `as` div/button, `selected`, `attention`, `highlighted` |
| Panel, PanelList | `components/ui/panel/Panel.tsx`, `components/ui/panelList/PanelList.tsx` | a sidebar panel and its scrolling list | |
| ShowMore | `components/ui/showMore/ShowMore.tsx` | full-width text button at the end of a list ("Full recap →") | |
| StatusText | `components/ui/statusText/StatusText.tsx` | one-line error or "saved" text | `variant` panel-error/form-error/form-ok, `as` p/span |
| StatusDot | `components/ui/statusDot/StatusDot.tsx` | green/red dot | `ok` |
| Spinner | `components/ui/spinner/Spinner.tsx` | inline spinner of work in progress (role progressbar) | `label` |
| InfoTip | `components/ui/infoTip/InfoTip.tsx` | "i" icon with a tooltip, next to a field | `label`, children = the text |
| Hint | `components/ui/hint/Hint.tsx` | quiet explanation under a form row | |
| RowHint | `components/ui/rowHint/RowHint.tsx` | small grey text at the end of a row (time, count) | |
| ViewerHead, ViewerPath | `components/ui/viewerHead/`, `components/ui/viewerPath/` | row above a viewer, and the open file's path | `as` div/nav |
| helpers | `utils/ColorUtils.ts`, `utils/ModelNameUtils.ts`, `utils/PlaceMenuUtils.ts` | `isHexColor`, `shortModel`, menu placement | |

## Shared pieces of a domain
| Name | Path | Use for |
|---|---|---|
| QueueView (review actions) | `components/memory/queueView/QueueView.tsx` | staged notes of the Memory tab with Apply, Edit then apply, Reject, bulk apply per session and a link to the source session (`applyStagingNote`, `rejectStagingNote`, `applySessionNotes` in `api/MemoryApi.ts`) |
| ExternalEdits, NoRemoteBanner | `components/memory/externalEdits/ExternalEdits.tsx`, `components/memory/noRemoteBanner/NoRemoteBanner.tsx` | Memory tab notice for files changed outside chassis (Undo, once per commit; a refused secret); project-home reminder of a memory without remote (`utils/NoRemoteUtils.ts`: back after 7 days) |
| GatherContext | `components/home/gatherContext/GatherContext.tsx` | project-home entry "Gather existing AI context": a banner when the project has little context and sources were found, then a dialog scan, confirm (token estimate), plan, confirm, apply; calls `api/ContextApi.ts` through `services/ContextService.ts` (`/api/context/*`); a model is asked only after each confirmation |
| ComposerBox | `components/chat/composerBox/ComposerBox.tsx` | the message box (text, `/` and `@`, mentions, attach, send/stop) of the conversation and the new-session form |
| Thread | `components/chat/thread/Thread.tsx` | the column of messages and cards (conversation, event stream) | `className` |
| JumpToLatest | `components/chat/jumpToLatest/JumpToLatest.tsx` | floating "back to the end" button of a thread | `onClick`, children |
| ChannelKicker | `components/chat/channelKicker/ChannelKicker.tsx` | the "CHANNEL" label of channel lines |
| ChatNode, SessionMenu | `components/chat/chatView/` | one node of the thread; the session actions menu (only ChatView uses them) |
| ToolCard | `components/runs/toolCard/ToolCard.tsx` | a tool call in the thread and in the run view |
| TextDiff | `components/runs/textDiff/TextDiff.tsx` | old/new text of one edit, line by line |
| RepoDiffView | `components/diff/repoDiffView/RepoDiffView.tsx` | the git diff browser of the right panel |
| HomeScreen | `components/home/homeScreen/HomeScreen.tsx` | centre pane with nothing open |
| SettingsSectionFrame | `components/settings/settingsSectionFrame/SettingsSectionFrame.tsx` | body + footer of a Settings section |
| NoticeToast, OfflineDialog | `components/globals/noticeToast/`, `components/globals/offlineDialog/` | page-level notice with Retry; connection-lost dialog |
| PaneHeader, PaneMessage, PaneColumn | `components/globals/paneHeader/`, `components/globals/paneMessage/`, `components/globals/paneColumn/` | bar above a pane; a pane that says one thing; full-height column in the right panel | |
| FocusedChannels, SubShellsPane | `components/sessions/focusedChannels/`, `components/sessions/subShellsPane/` | right-panel tabs of the open session |
| FolderDialogButton | `components/project/folderPicker/FolderDialogButton.tsx` | "Choose folder…", the OS folder dialog shown only when this machine has one: the add-project wizard, the onboarding's project step and the Locate row of a missing project |

## Hooks (`hooks/`)
| Name | Path | Returns |
|---|---|---|
| useAppNavigation | `hooks/useAppNavigation.ts` | `go`, phone `pane`, `openRun/openViewer/openDiff/...` (the URL is the state) |
| useProjectInfo | `hooks/useProjectInfo.ts` | project name, layout, user name; sets the tab title |
| useComposerSourcesState | `hooks/useComposerSourcesState.ts` | file paths for `@` mentions (served through `contexts/ComposerSourcesContext.tsx`) |
| useReadTracking, useTurnRead | `hooks/useReadTracking.ts`, `hooks/useTurnRead.ts` | marks turns read, tells the shell the unread count; the read marks |
| useRuns, useChannels, useConnections, useAllProjectRuns | `hooks/` | lists kept in step by the event stream (`useRuns` fetches again only if the stream is down) |
| useNow | `hooks/useNow.ts` | wall clock each second while a run is live |
| useProjects | `hooks/useProjects.ts` | project list + live counts |
| useServerWatch | `hooks/useServerWatch.ts` | `offline`, `unauthorized`, `online` |
| useUsage, useTheme, usePhone, usePanelWidth, usePanelOpen | `hooks/` | usage blocks, theme, phone flag, remembered panel sizes |
| useSessionStream, useThreadScroll, useChannelActions, useApprovalDecisions | `hooks/` | the parts of ChatView |
| useHistory, useComposerSuggestions, usePersistedDraft | `hooks/` | older messages; `/` and `@` suggestions; draft per session |
| useSectionStatus, useSettings | `hooks/` | saving/saved/note of a Settings section; the project settings |
| useFileTree, useMemoryIndex, useTodos, useShellTabs | `hooks/` | tree, memory index, todo board, shell tabs |
| usePageActive | `hooks/usePageActive.ts` | `usePageActive`, `isPageActive` (no work on a hidden page) |

## API layer (`api/`, the only place that talks to the server)
| Module | Main functions |
|---|---|
| `api/config/apiClient.ts` | `apiGet/Post/Put/Patch/Delete`, `ApiError`, `fetchHealth`, `authReady`, `reportClientError`, `stripTokenFromUrl`; `api/config/projectUrl.ts`: `projectUrl` |
| `api/ClientApi.ts`, `api/HealthApi.ts` | re-exports of the client; `isApiError`, `probeHealth` |
| `api/SessionsApi.ts` | sessions (create, send, interrupt, approvals, close, trash), connections (list, check, save, secret) and harnesses (`listHarnesses`) |
| `api/RunsApi.ts` | `listRuns`, `listProjectRuns`, `getEvents`, `followRun`, `markRunDone`, `resumeRun` |
| `api/ChannelsApi.ts`, `FilesApi.ts`, `MemoryApi.ts`, `ProjectsApi.ts`, `ProjectApi.ts`, `SettingsApi.ts`, `TodosApi.ts`, `UsageApi.ts`, `ServerApi.ts` | one function per endpoint |
| `api/FollowApi.ts` | `followSocket` (WebSocket with reconnect) |
| `api/EventsApi.ts` | `openEventStream` (`/api/events`) |

## Services, utils and contexts
| Name | Path | Use for |
|---|---|---|
| `useTranslation`, `i18n.t`, `LANGUAGES` | `libs/lang/i18n.ts`, `libs/lang/languages.ts`, `libs/lang/<lng>/<namespace>.json` | every user-visible string: components `useTranslation("<ns>")`, services and utils `i18n.t("<ns>:<group>.<key>")`; a language is a folder + one entry in `LANGUAGES`; `setLanguage` switches and remembers it |
| `subscribeLive`, `liveState` | `services/LiveFeedService.ts` | the one shared push stream |
| `parseLocation`, `formatLocation`, `UiLocation` | `utils/UrlStateUtils.ts` | the URL ↔ `UiLocation` |
| timeline node types | `utils/TimelineUtils.ts` | events → thread nodes |
| `displayStatus`, `needsYou`, `isRunActive` | `services/RunsService.ts` | run status and labels |
| `isHidden`, `orchestratorColor` | `services/RunsTiersService.ts` | "needs you" tiers |
| `isTurnUnread`, `unreadCount`; `isUnread`, `sessionsBadgeCount` | `services/RunsTurnReadService.ts`, `services/RunsUnreadService.ts` | read marks |
| `connectionCapabilities`, `canFork`, `policyOnly` | `services/ConnectionsCapabilitiesService.ts` | what the agent of a connection advertised on its last probe (fork, resume, modes, write guard) |
| `buildModelOptions`, `startModel` | `services/ConnectionsModelOptionsService.ts` | the `connection\|model` choices; a connection whose agent lists no model gets one "the harness decides" choice |
| `buildUsageBlocks`, `summaryOf` | `services/UsageService.ts` | the usage footer: titles from the connection label, rows from the kind of each entry (windows, balance, stats) |
| `connectionColor` | `utils/ConnectionColorsUtils.ts` | badge colour of a connection, else of its harness |
| `harnessLabel` | `utils/HarnessUtils.ts` | the harness column: its name, plus "API key" when the connection has an endpoint |
| `buildExport`, `downloadMarkdown` | `services/ExportMarkdownService.ts` | export a conversation |
| `SECTIONS`, `GROUPS` | `utils/enums/SettingsSections.ts` | the Settings sections and groups |
| contexts | `contexts/` | composer sources, model labels, connection colours (`ConnectionColorsContext`), repos, todos |
| shared types | `globals/ts/types/{DataInterfaces,ReqInterfaces,ResInterfaces}.ts` | the API's data shapes |

## Styles (`globals/styles/`)
`App.scss` (imports the rest), `_var.scss` (tokens), `theme.scss` (light/dark), `_reset.scss`,
`_typography.scss`, `_mixins.scss` (`press-feedback`, `card-surface`). No other shared partial: every
other rule is the `.scss` of the component that owns it. `card-surface` is the border, radius and
background that `Select`'s menu, `Modal`, `ClosedBar`, the user message bubble, the composer's
suggestion list and the event stream's task prompt share; `TimelineCard` is the one card component (the other surfaces are different things:
a menu, a dialog, a bar, a bubble).
