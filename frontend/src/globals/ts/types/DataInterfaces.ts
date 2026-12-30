import type { RunSummary } from "@/globals/ts/types/ResInterfaces";
import type { components } from "./api.gen";

type Schema<K extends keyof components["schemas"]> = components["schemas"][K];

/**
 * Agent Client Protocol v1 — the subset chassis uses, plus the chassis envelope.
 *
 * Hand-written from the protocol schema the backend validates against:
 * `agentclientprotocol/agent-client-protocol` `schema/v1/schema.json`,
 * commit d971c3ae0fbf (2026-10-22), protocol version 1. Only the members the app renders are
 * typed here; unknown members are ignored, exactly as the protocol requires.
 *
 * The chassis envelope is ours: a log line is not an ACP frame. Its own fields stay snake_case,
 * the ACP payloads inside it keep the protocol's camelCase and its `sessionUpdate` discriminator.
 */

export type ToolKind =
  | "read"
  | "edit"
  | "delete"
  | "move"
  | "search"
  | "execute"
  | "think"
  | "fetch"
  | "switch_mode"
  | "other";

export type ToolCallStatus = "pending" | "in_progress" | "completed" | "failed";

/**
 * What a tool call is, whatever agent made it: chassis normalises every ACP tool call in the
 * backend (`runs/tool_view.py`), so the UI never reads an adapter's raw shape.
 */
export interface ToolView {
  type:
    | "subagent"
    | "command"
    | "read"
    | "edit"
    | "search"
    | "fetch"
    | "think"
    | "other";
  /** A short name for the call: the agent's type or tool name. */
  label: string;
  /** One line of its input, as `key: value`. */
  summary: string;
  /** The call this one belongs to (a subagent's children). */
  parent_id: string | null;
  /** Not a row of its own: an agent's automatic review, tied to the call it assesses. */
  hidden?: boolean;
  /** The reviewed call's id and what the review decided, on a hidden review. */
  review_target?: string | null;
  review_status?: "approved" | "denied" | "";
  /** On the reviewed call: its automatic approval or denial. */
  review?: "approved" | "denied";
}

/** One editor installed on this machine, as the server detected it.
 *  `command` is what is stored and run (one executable, never a shell); `icon` is a data URL
 *  from its .desktop file, empty when there is none (the UI then draws the generic glyph). */
export type EditorOption = Schema<"EditorEntry">;

export type StopReason =
  "end_turn" | "max_tokens" | "max_turn_requests" | "refusal" | "cancelled";

export type PermissionOptionKind =
  "allow_once" | "allow_always" | "reject_once" | "reject_always";

export type PlanEntryPriority = "high" | "medium" | "low";
export type PlanEntryStatus = "pending" | "in_progress" | "completed";
export type NoticeSeverity = "info" | "warning" | "error";

/** ACP metadata: free-form, never interpreted. */
export type Meta = Record<string, unknown> | null;

export interface TextContent {
  type: "text";
  text: string;
}

/** Chassis writes text content today; ACP also allows images, audio and resources. */
export type ContentBlock = TextContent;

export interface ContentChunk {
  content: ContentBlock;
  messageId?: string | null;
  _meta?: Meta;
}

export interface Diff {
  type: "diff";
  path: string;
  oldText?: string | null;
  newText: string;
  _meta?: Meta;
}

export interface ContentToolCallContent {
  type: "content";
  content: ContentBlock;
  _meta?: Meta;
}

export interface TerminalToolCallContent {
  type: "terminal";
  terminalId: string;
  _meta?: Meta;
}

export type ToolCallContent =
  ContentToolCallContent | Diff | TerminalToolCallContent;

export interface ToolCallLocation {
  path: string;
  line?: number | null;
  _meta?: Meta;
}

export interface ToolCall {
  toolCallId: string;
  title: string;
  name?: string | null;
  kind?: ToolKind | null;
  status?: ToolCallStatus | null;
  content?: ToolCallContent[] | null;
  locations?: ToolCallLocation[] | null;
  rawInput?: unknown;
  rawOutput?: unknown;
  _meta?: Meta;
}

/** The update of a permission request: like a tool call, but the title may be absent. */
export interface ToolCallUpdate extends Omit<ToolCall, "title"> {
  title?: string;
}

export interface PlanEntry {
  content: string;
  priority: PlanEntryPriority;
  status: PlanEntryStatus;
  _meta?: Meta;
}

/** What the server knows about one attached file: never its content. */
export interface AttachmentInfo {
  id: string;
  name: string;
  size: number;
  mime: string;
}

export interface UserMessageChunk extends ContentChunk {
  sessionUpdate: "user_message_chunk";
  /** The files attached to this message, when there are any. */
  attachments?: AttachmentInfo[] | null;
}

export interface AgentMessageChunk extends ContentChunk {
  sessionUpdate: "agent_message_chunk";
}

export interface AgentThoughtChunk extends ContentChunk {
  sessionUpdate: "agent_thought_chunk";
}

export interface ToolCallStart extends ToolCall {
  sessionUpdate: "tool_call";
}

export interface ToolCallProgress extends ToolCallUpdate {
  sessionUpdate: "tool_call_update";
}

export interface PlanUpdate {
  sessionUpdate: "plan";
  entries: PlanEntry[];
  _meta?: Meta;
}

export interface NoticeUpdate {
  sessionUpdate: "notice";
  severity: NoticeSeverity;
  title: string;
  description?: string | null;
  /** Names a known notice (the guard's denials): the UI translates it from this and the fields below. */
  code?: string | null;
  /** The file concerned, relative to the project when inside it. */
  path?: string | null;
  roots?: string[] | null;
  /** The tool call the notice is about. */
  toolCallId?: string | null;
  _meta?: Meta;
}

export type SessionUpdate =
  | UserMessageChunk
  | AgentMessageChunk
  | AgentThoughtChunk
  | ToolCallStart
  | ToolCallProgress
  | PlanUpdate
  | NoticeUpdate;

export interface PermissionOption {
  optionId: string;
  name: string;
  kind: PermissionOptionKind;
  _meta?: Meta;
}

export type PermissionOutcome =
  { outcome: "selected"; optionId: string } | { outcome: "cancelled" };

/** The scope an "Always allow" of a permission request covers, as the card shows it. */
export interface AlwaysScope {
  kind: "command" | "host" | "project_files" | "tool";
  value: string;
}

/** `session/request_permission` and its resolution, as chassis logs them. */
export interface PermissionPayload {
  approval_id: string;
  /** The `ToolCallUpdate` of the request (absent on a resolution). */
  toolCall?: ToolCallUpdate | null;
  options?: PermissionOption[] | null;
  /** What "Always allow" would cover; absent when the card must not offer it. */
  alwaysScope?: AlwaysScope | null;
  /** The chassis view of the call; absent when the request carried no call. */
  view?: ToolView | null;
  outcome?: PermissionOutcome | null;
}

export interface ClaudeMeta {
  subtype?: string;
  cost_usd?: number;
  num_turns?: number;
  toolUseId?: string | null;
  toolName?: string | null;
  [key: string]: unknown;
}

export interface TurnPayload {
  stopReason: StopReason;
  is_error: boolean;
  text: string | null;
  _meta?: { claude?: ClaudeMeta } | null;
}

export interface InitPayload {
  model: string | null;
  _meta?: { claude?: ClaudeMeta } | null;
}

/**
 * One event from a run log: chassis envelope around ACP v1 payloads.
 *
 * The envelope fields come from the contract. The contract types the payloads as free-form
 * objects (the backend does not duplicate the ACP schema), so this view type, and only this one,
 * narrows them to the ACP members the UI renders.
 */
export type ChassisEvent = Omit<
  Schema<"ChassisEvent">,
  "update" | "permission" | "turn" | "init" | "channel" | "tool_view"
> & {
  update: SessionUpdate | null;
  permission: PermissionPayload | null;
  turn: TurnPayload | null;
  init: InitPayload | null;
  /** A channel draft/message/state/gate card. */
  channel: ChannelEvent | null;
  /** The chassis view of a tool call; null for every other event. */
  tool_view: ToolView | null;
};

/** One side of a channel. */
export type ChannelMember = Schema<"ChannelMember">;

/** An open session the draft card can target. */
export type ChannelTarget = Schema<"SessionTarget">;

export type ApprovalInfo = Schema<"ApprovalInfo">;

export type ChannelScope = "projects";

/** Where a first message goes: an existing session, a new one, or another project's lead. */
export interface ChannelTargetSpec {
  session?: string;
  channel?: string;
  project?: string;
  project_name?: string;
  title?: string;
  new?: {
    preset?: string;
    kind?: "reasoning" | "worker";
    title?: string;
    connection?: string;
    model?: string;
    effort?: string;
    /** What a worker of a spec starts as, read by chassis from the spec. */
    start?: { spec: string; repos: string[]; branch: string; folder: string };
  };
}

/** The draft of a first message, shown in the sender's thread with Send / Cancel. */
export interface GateCommand {
  repo: string;
  cmd: string;
  exit_code: number | null;
  summary_line: string;
  duration_ms: number;
  timed_out: boolean;
  skipped: boolean;
  truncated?: boolean;
  output_url?: string;
}

export interface GateResult {
  ok: boolean;
  number: number;
  summary: string;
  commands: GateCommand[];
  duration_ms: number;
  created_at?: string;
  skipped?: string;
  /** The gate did not run: a restricted project, or checks not accepted. */
  refused?: "restricted" | "not_accepted";
}

/** One `channel` event payload: draft, message, state change or gate result. */
export interface ChannelEvent {
  kind: "draft" | "message" | "state" | "gate" | "system";
  /** Set on events of the channels between leads of different projects. */
  scope?: ChannelScope;
  from_project?: string | null;
  to_project?: string | null;
  message_id?: number | null;
  channel_id?: string | null;
  draft_id?: string;
  from?: string;
  from_title?: string;
  from_kind?: SessionKind | null;
  to?: string | null;
  to_title?: string;
  to_kind?: SessionKind | null;
  text?: string;
  status?: string;
  target?: ChannelTargetSpec;
  reason?: string | null;
  members?: Array<{ id: string; title: string }>;
  gate?: GateResult;
  created_at?: string;
  delivered_at?: string | null;
}

export interface TreeEntry {
  name: string;
  path: string;
  type: "dir" | "file";
  size?: number;
  mtime: number | string;
  repo?: string | null;
}

export interface RepoInfo {
  path: string;
  branch: string;
  /** The branch the others are compared with, as the repo says: `main`, `master`, `origin/develop`… */
  default_branch: string;
  dirty: boolean;
  /** A repo with no commit yet: its branch exists, but there is nothing to compare. */
  empty?: boolean;
  ahead?: number;
  behind?: number;
}

export interface DiffFileStat {
  path: string;
  added: number | null;
  deleted: number | null;
}

export type FollowState = "connecting" | "open" | "closed";

/** A long action in its own view (`ui/ProgressResult`): on its way, done, or failed. */
export type ProgressResultState = "running" | "ok" | "error";

export interface SocketFollowHandlers {
  /** Called with every parsed JSON message; return value is ignored. */
  onMessage: (message: unknown) => void;
  onStateChange?: (state: FollowState) => void;
}

export type MemoryScope = "project" | "user";

export type MemoryGroup =
  | "project"
  | "profile"
  | "preferences"
  | "index"
  | "todo"
  | "topics"
  | "areas"
  | "people"
  | "inbox"
  | "context";

export interface MemoryFileInfo {
  /** Which store the file is in; project files come without it. */
  scope?: MemoryScope;
  path: string;
  group: MemoryGroup;
  name: string;
  description: string;
  updated: string;
  aliases: string[];
  size: number;
}

export interface FactTag {
  kind: "stated" | "accepted" | "log";
  date?: string;
}

export interface MemoryFact {
  line: number;
  text: string;
  tags: FactTag[];
}

export interface MemoryCommit {
  sha: string;
  date: string;
  subject: string;
  files: string[];
  undoable?: boolean;
  reverted_by?: string | null;
  notes?: number[];
  /** Who made it: `ui`, `session`, `external/<harness>`, `external/files`, or none. */
  source?: string | null;
  kind?: string | null;
  provider?: string | null;
  /** Set by the history view: which store the commit is in. */
  scope?: MemoryScope;
}

export type UndoErrorCode =
  "not_undoable" | "already_reverted" | "dirty" | "conflict";

export type NoteKind = "remember" | "update" | "forget";
export type NoteStatus = "pending" | "flushed" | "rejected";

export interface MemoryNote {
  id: number;
  created_at: string;
  session_id: string | null;
  source: string;
  kind: NoteKind;
  text: string;
  target: string | null;
  status: NoteStatus;
  reason: string | null;
  commit_sha: string | null;
  flushed_at: string | null;
}

// -- user memory (global: the person's own repo) ------------------------------------------

export interface SyncStatus {
  repo: boolean;
  remote: string;
  /** Commits not on the remote; null without a remote. */
  unpushed: number | null;
  /** The two commit counts of a branch that cannot be rebased onto the remote. */
  diverged?: { ahead: number; behind: number } | null;
  /** The last failed automatic push. */
  auto_error?: string | null;
}

/** What changed outside chassis: edits already committed, files refused. */
export interface ExternalEdit {
  sha: string;
  date: string;
  files: string[];
  undoable: boolean;
}

export interface ExternalState {
  edits: ExternalEdit[];
  refused: string[];
}

export interface UserProposal {
  id: number;
  created_at: string;
  session_id: string | null;
  tool: string;
  path: string;
  before_text: string;
  after_text: string;
  status: string;
  /** The file changed since the agent proposed this: it cannot be applied. */
  stale: boolean;
}

export interface InitStep {
  action: string;
  path: string;
  note: string;
}

/** A subagent (Task/Agent tool call) started by a session or worker. */
export interface SubagentInfo {
  tool_use_id: string;
  name: string;
  description: string;
  /** `stopped`: the run ended while it ran, so it never reported back. */
  status: "running" | "done" | "error" | "stopped";
  started_seq: number;
  /** The log line's own timestamps: when it started, and when it ended. */
  started_at?: string | null;
  ended_at?: string | null;
}

export type SessionKind = "reasoning" | "worker";

export interface RunSnapshotMessage {
  type: "snapshot";
  summary: RunSummary;
  events: ChassisEvent[];
}

export interface RunEventsMessage {
  type: "events";
  events: ChassisEvent[];
}

export interface RunSummaryMessage {
  type: "summary";
  summary: RunSummary;
}

export type RunStreamMessage =
  RunSnapshotMessage | RunEventsMessage | RunSummaryMessage;

export interface RunFollowHandlers {
  onSnapshot?: (message: RunSnapshotMessage) => void;
  onEvents?: (events: ChassisEvent[]) => void;
  onSummary?: (summary: RunSummary) => void;
  onStateChange?: (state: FollowState) => void;
}

export type PermissionMode = "default" | "acceptEdits" | "auto";
export type ApprovalDecision = "allow" | "deny" | "allow_always";

/** What the agent of a connection advertised on its last probe (part of ``ConnectionInfo``). */
export interface EngineCapabilities {
  fork: boolean;
  resume: boolean;
  mcp_http: boolean;
  system_prompt: boolean;
  /** The ids of the permission modes the agent offers. */
  modes: string[];
  /** The chassis permission modes the agent really has, in ``PERMISSION_MODES`` order. */
  permission_modes: PermissionMode[];
  /** ``policy`` = the agent's own permission config, not a sandbox; ``hook`` = a real intercept. */
  write_guard: "hook" | "policy" | "none";
  /** Automatic uses the agent's own reviewer mode on this connection. */
  auto_review: boolean;
}

/** One row of ``GET /api/harnesses``: an agent CLI chassis can start, and what it lacks here. */
export interface HarnessInfo {
  id: string;
  label: string;
  installed: boolean;
  /** The required commands that are not on PATH. */
  missing: string[];
  verified: boolean;
  docs?: string | null;
  via?: string | null;
  /** Whether a connection may point it at another API server. */
  supports_endpoint: boolean;
  /** The command the user runs to sign in. */
  login_hint: string;
  /** The ids of its connections that are offered in Settings. */
  configured: string[];
  /** The agent's own login: ok, signed_out, expired or unknown (never shown as ok). */
  login_state?: string;
  /** When the login stops working, if the agent says. */
  login_expires?: string | null;
  /** The kind of login: account, api_key, providers or console. */
  login_kind?: string;
  /** The plan ("claude.ai · Pro", "ChatGPT") or the provider names. */
  login_detail?: string | null;
}

/** One known provider and its addresses: the models are read live, never here. */
export interface PresetEndpoint {
  id: string;
  label: string;
  url: string;
}

export interface ProviderPreset {
  id: string;
  label: string;
  /** The well-known variable a key may live in; only whether it exists is sent. */
  env: string;
  env_found: boolean;
  docs: string;
  endpoints: PresetEndpoint[];
}

export interface SessionSnapshotMessage {
  type: "snapshot";
  summary: RunSummary;
  events: ChassisEvent[];
  approvals: ApprovalInfo[];
}

export interface SessionEventsMessage {
  type: "events";
  events: ChassisEvent[];
}

export interface SessionDeltaMessage {
  type: "delta";
  text: string;
}

export interface SessionSummaryMessage {
  type: "summary";
  summary: RunSummary;
}

export interface SessionApprovalMessage extends ApprovalInfo {
  type: "approval";
}

export type SessionStreamMessage =
  | SessionSnapshotMessage
  | SessionEventsMessage
  | SessionDeltaMessage
  | SessionSummaryMessage
  | SessionApprovalMessage;

export interface SessionFollowHandlers {
  onSnapshot?: (message: SessionSnapshotMessage) => void;
  onEvents?: (events: ChassisEvent[]) => void;
  onDelta?: (text: string) => void;
  onApproval?: (approval: ApprovalInfo) => void;
  onSummary?: (summary: RunSummary) => void;
  onStateChange?: (state: FollowState) => void;
}

export interface TrashedRun {
  run_id: string;
  title: string;
  kind: string | null;
  deleted_at: string;
}

/**
 * App-level settings (``/api/settings``): the look of the app and of this project.
 *
 * The model of every session kind is not set here: the user picks the
 * model in the new-session form every time, and the fallback is the first enabled model of the
 * first available connection (see `home/modelOptions.firstChoice`).
 */

export interface Appearance {
  /** Badge color per connection id, ``#rrggbb`` (app-level, kept in the user's config.toml). */
  connection_colors: Record<string, string>;
  /** Badge color of this project, ``#rrggbb`` (kept in the project's chassis.toml). */
  project_color?: string | null;
}

/** One slash command an agent advertises over ACP. */
export interface AgentCommand {
  name: string;
  description: string;
  /** The input the command takes, when the agent says (e.g. "<path>"). */
  hint?: string | null;
}

export interface TodoItem {
  id: string;
  /** 1 (highest) to 3; absent on Done items. */
  priority?: number;
  /** Finish date, Done items only. */
  date?: string;
  /** Raw line text, with the See and Sessions fields. */
  text: string;
  title: string;
  /** Where the details live, e.g. ``areas/f1-workbench.md#Now``; empty when none. */
  see: string;
  /** Run ids of the sessions started from this todo. */
  sessions: string[];
}

/** One rate-limit window of a subscription plan (Claude). */
export interface UsageWindow {
  name: string;
  used_percentage: number;
  resets_at: string;
}

/** One connection block of ``GET /api/usage``; never contains secrets. */
export interface UsageConnection {
  connection: string;
  label?: string | null;
  kind: "windows" | "balance" | "stats";
  windows?: UsageWindow[];
  balance_usd?: number | null;
  currency?: string | null;
  updated_at?: string | null;
  source?: string | null;
  /** ``stats`` only: the numbers ``opencode stats`` reports for the last days. */
  sessions?: number | null;
  prompts?: number | null;
  tokens_in?: number | null;
  tokens_out?: number | null;
  cache_read?: number | null;
  cost_usd?: number | null;
  /** The last known value is being served because the live source failed. */
  stale?: boolean;
  /** ``stats`` only: why there are no Go windows. */
  go_missing?: "console" | "plan" | null;
}

/** A message between the shell and a project frame (same origin only). */
export type ShellMessage =
  | { chassis: true; t: "open"; id: string | null; path?: string }
  | { chassis: true; t: "close"; id: string }
  | { chassis: true; t: "path"; id: string; path: string }
  | { chassis: true; t: "unread"; id: string; count: number }
  | { chassis: true; t: "key"; action: TabAction }
  | { chassis: true; t: "hello" }
  | { chassis: true; t: "goto"; path: string }
  | { chassis: true; t: "search" }
  | { chassis: true; t: "projects" }
  | { chassis: true; t: "tabs"; open: string[]; active: string | null };

export type TabAction = { kind: "goto"; n: number } | { kind: "close" };

export type TabId = "sessions" | "files";

export type Viewer = {
  kind: "file" | "memory";
  path: string;
};

export type DisplayStatus =
  "running" | "waiting" | "idle" | "done" | "error" | "lost";
