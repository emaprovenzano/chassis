import type {
  Appearance,
  EngineCapabilities,
  InitStep,
  ChassisEvent,
  DiffFileStat,
  MemoryFact,
  MemoryFileInfo,
  SyncStatus,
  TodoItem,
  TreeEntry,
  UsageConnection,
  AgentCommand,
} from "@/globals/ts/types/DataInterfaces";
import type { components } from "./api.gen";

type Schema<K extends keyof components["schemas"]> = components["schemas"][K];

export type Health = Schema<"Health">;
/** One signed-in window or browser, as Settings › Server lists it. */
export type LoginInfo = Schema<"LoginInfo">;
export type LoginList = Schema<"LoginList">;
export type RevokedCount = Schema<"RevokedCount">;
export type SpecEntry = Schema<"SpecEntry">;
/** One channel between two sessions, as the API lists it. */
export type Channel = Schema<"ChannelInfo">;
/** One message of a channel, read-only. */
export type ChannelMessage = Schema<"ChannelMessage">;
/** A run plus the state derived by the backend from its process, log and clock. */
export type RunSummary = Schema<"RunSummary">;
/** The question waiting for the user's answer in a session. */
export type Question = Schema<"Question">;
export type QuestionItem = Schema<"QuestionItem">;
export type QuestionOption = Schema<"QuestionOption">;
/** Whether one agent CLI has an update, and the state of its update run. */
export type HarnessUpdate = Schema<"HarnessUpdate">;
export type ProjectCard = Schema<"ProjectCard">;
export type ChannelDraftConfirmed = Schema<"DraftConfirmed">;
export type MessageState = Schema<"MessageState">;
export type StatusReply = Schema<"StatusReply">;
export type SessionStatusReply = Schema<"SessionStatusReply">;
export type PermissionModeReply = Schema<"PermissionModeReply">;
export type EffortReply = Schema<"EffortReply">;
export type ApprovalResolved = Schema<"ApprovalResolved">;

export interface TreeResponse {
  path: string;
  entries: TreeEntry[];
}

export interface FileContent {
  path: string;
  size: number;
  mtime: number | string;
  encoding: "utf-8" | "binary";
  text?: string;
  truncated: boolean;
  sha256: string;
}

export interface PathsResponse {
  paths: string[];
  truncated: boolean;
}

export interface BranchesResponse {
  repo: string;
  current: string;
  branches: string[];
}

export interface DiffResponse {
  repo: string;
  base: string;
  head: string | null;
  diff: string;
  truncated: boolean;
  files: DiffFileStat[];
}

export interface MemoryListing {
  root: string;
  files: MemoryFileInfo[];
}

export interface MemoryFileDetail {
  path: string;
  frontmatter: Record<string, unknown>;
  body: string;
  facts: MemoryFact[];
}

export interface UndoResult {
  sha: string;
  reverted: string;
  files: string[];
}

export interface UserMemoryListing {
  root: string;
  exists: boolean;
  files: MemoryFileInfo[];
  pending: number;
  sync: SyncStatus | null;
}

export interface SyncOverview {
  user: SyncStatus | null;
  push: "manual" | "on-stop" | "auto";
  /** The backup repository URL; empty when none is set. */
  backup: string;
  projects: Record<string, SyncStatus>;
}

/** One memory in the backup repository: `user`, or a project by its id. */
export interface BackupStore {
  branch: string;
  name: string;
  unpushed: number | null;
  last_push: string | null;
  diverged?: { ahead: number; behind: number } | null;
}

export interface BackupStatus {
  backup: string;
  backup_dir: string;
  /** The name the exported file would have now, from the server (one source). */
  export_name: string;
  stores: BackupStore[];
  restorable: { id: string; name: string; source: string }[];
  /** The project ids already on this machine: a backup branch with one of them is not offered. */
  registered: string[];
}

export interface BackupPushRow {
  branch: string;
  name: string;
  ok: boolean;
  error: string | null;
}

/** A memory found in a backup (a repository or a file). */
export interface BackupRow {
  branch: string;
  kind: "user" | "project";
  id: string;
  name: string;
  updated: string;
  /** The user row only: the memory here already has content of its own. */
  has_content?: boolean;
}

export interface RestoreResult {
  user: boolean;
  projects: string[];
  /** Projects already registered here: their memory was left as it is. */
  already?: string[];
}

export interface PushResult {
  ok: boolean;
  error?: string;
  diverged?: { ahead: number; behind: number };
  unpushed?: number | null;
}

export interface FetchResult {
  ok: boolean;
  error: string | null;
  /** Commits to send to the remote (null when the fetch failed or there is no remote). */
  ahead: number | null;
  /** Commits the remote has and this copy does not. */
  behind: number | null;
}

/** Project metadata served by the backend. */
export interface ProjectInfo {
  name: string;
  root?: string;
  meta_dir?: string;
  /** Meta dir relative to the root (absolute when it lies outside the root). */
  meta_path?: string;
  /** Git repos of the project relative to the root; "." is the root itself. */
  repos?: string[];
  /** Trusted or Restricted; missing on an older backend. */
  trusted?: boolean | null;
}

/** A refusal or warning of the init plan: the server sends its code, parameters and English text. */
export interface PlanMessage {
  code: string;
  params?: Record<string, string | number>;
  text: string;
}

/** What `chassis init` would do for a folder; nothing is written by asking. */
export interface InitPlan {
  root: string;
  meta: string;
  repair: boolean;
  broad: boolean;
  warnings: PlanMessage[];
  steps: InitStep[];
  changes: number;
  /** Older notes folders left beside the new `.chassis/`: `chassis context` gathers them. */
  legacy_metas?: string[];
  /** The folder holds files beyond `.git`, `.chassis` and what chassis writes: context to gather. */
  has_material?: boolean;
  /** The folder already has a memory (`.chassis/` is present and not empty). */
  has_memory?: boolean;
  /** The folder already has a memory with content: replacing it asks for an explicit yes. */
  memory_has_content?: boolean;
  /** No git conventions or checks yet: the form is shown. */
  needs_conventions?: boolean;
  defaults_git?: Record<string, string>;
  suggested_checks?: { repo: string; cmd: string }[];
  /** The folder is already a registered project: it is opened, not added again. */
  already_registered?: { id: string; name: string } | null;
  /** The folder is a copy of this project: adding it makes a new project. */
  copy_of?: { id: string; name: string } | null;
  /** The folder's settings a person would trust; shown even when empty. */
  trust_items?: TrustItem[];
}

/** One thing a person trusts in a folder: a file or folder, or a project check. */
export type TrustItem =
  { kind: "file"; path: string } | { kind: "check"; repo: string; cmd: string };

export interface AppSettingsData {
  language: string | null;
  user_name: string;
  /** Name, language and theme the user memory holds (null each when missing, or no memory yet). */
  identity?: {
    name: string | null;
    language: string | null;
    theme: string | null;
  } | null;
  /** The first-run onboarding is over (or the install is not a first run). */
  onboarded?: boolean;
  memory?: {
    remote: string;
    push: "manual" | "on-stop" | "auto";
    backup?: string;
    backup_dir?: string;
  };
  /** The editor the session card opens the project root in. */
  editor?: {
    /** The command set in Settings › General; empty when unset. */
    command: string;
    /** The executable really found: the command, else the first known editor on PATH. */
    resolved: string | null;
  } | null;
  /** The editors installed on this machine: what every editor picker offers. */
  editors?: { command: string; label: string; icon: string }[];
  extraction?: {
    enabled: boolean;
    connection: string;
    model: string;
    idle_minutes: number;
    min_turns: number;
    stop_min_turns: number;
    /** What the extraction really runs on (the automatic choice, resolved). */
    resolved?: {
      connection: string;
      model: string;
      effort: string | null;
    } | null;
  };
  defaults_git?: Record<string, string>;
}

export interface ConnectionInfo {
  id: string;
  label: string;
  /** The harness row this connection runs on, and its name. */
  harness: string;
  harness_label: string;
  models: string[];
  /** Every model the connection can offer (the picker lists these); older backends omit it. */
  available_models?: string[];
  /** What the agent lists now (its live or saved listing); absent = the agent was never asked. */
  offered_models?: string[] | null;
  available: boolean;
  reason: string | null;
  /** Optional: an older backend does not send them. */
  capabilities?: EngineCapabilities;
  harness_verified?: boolean;
  harness_installed?: boolean;
  docs_url?: string | null;
  /** The effort values each model advertises (empty when unknown). */
  efforts?: Record<string, string[]>;
  /** Another API server for the harness: the base URL the connection points at. */
  endpoint?: string | null;
  executable?: string | null;
  config_dir?: string | null;
  /** Where the key lives: ``keyring``, ``command``, ``file`` or nothing. Never the value. */
  secret_source?: string | null;
  /** ``command`` only: the command to show in the edit modal (the user's, not a secret). */
  secret_command?: string | null;
  /** The user's default model and effort for a new session on this connection. */
  default_model?: string | null;
  default_effort?: string | null;
  /** The list is the last saved one: the connection could not be asked just now. */
  models_stale?: boolean;
  /** The agent's login when its last model listing failed for it: ``signed_out`` or ``expired``. */
  login_state?: string | null;
  /** The command that signs the agent in again. */
  login_hint?: string | null;
  /** Display names by model id (Claude Pro: the names `/model` shows); absent = show the id. */
  model_labels?: Record<string, string>;
  /** The section each model is filed under ("OpenCode Go"), as its agent writes it. */
  model_sections?: Record<string, string>;
  /** The agent's own slash commands from its last probe; older backends omit it. */
  commands?: AgentCommand[];
}

/** ``POST /api/connections/check``: whether the thing is there, and its models. */
export interface ConnectionCheck {
  id: string;
  ok: boolean;
  /** One plain sentence for the user; ``details`` is the technical text behind it. */
  error: string | null;
  details?: string | null;
  label: string;
  harness: string;
  models: string[];
  /** Display names by model id (the names Claude Code's `/model` shows). */
  model_labels?: Record<string, string>;
  installed?: boolean;
  verified?: boolean;
  docs_url?: string | null;
  via?: string | null;
}

export interface ConnectionTestResult {
  ok: boolean;
  status: number | null;
  error: string | null;
  /** What the test concluded: ok / key_refused / wrong_address / unknown_model / unreachable. */
  case?: string | null;
  /** The English sentence, for callers that do not know ``case``. */
  reason?: string | null;
  details?: string | null;
}

export interface ConnectionModelsResult {
  ok: boolean;
  models: string[];
  /** False when the server does not list its models: the user types them. */
  listing: boolean;
  /** A code the UI translates; the raw text stays in ``details``. */
  case?: string | null;
  details?: string | null;
  status?: number | null;
}

export interface KeyringStatus {
  available: boolean;
  /** Why not: ``module_missing``, ``no_backend``, ``insecure_backend``, ``unreachable``. */
  kind: string | null;
  reason: string | null;
}

/** Whether a connection's key resolves right now (keyring entry there, command prints something). */
export interface ConnectionSecretStatus {
  ok: boolean;
  /** A code the UI translates (``no_key``, ``command_empty``, ``module_missing``, …). */
  case: string | null;
  details: string | null;
}

/** One page of the conversation the session continued from (namespaced ``seq``). */
export interface HistoryPage {
  events: ChassisEvent[];
  next_cursor: string | null;
  total_messages: number;
}

/** Idle seconds after which the server closes a session; the sidebar moves it to Recenti then. */
export interface IdleCloseSeconds {
  orchestrator: number;
  worker: number;
}

export interface Settings {
  appearance?: Appearance;
  idle_close_s?: IdleCloseSeconds;
}

export interface ProjectConventions {
  git: Record<string, string>;
  checks: { repo: string; cmd: string }[];
  /** Channel behaviour: messages without a user action before the channel pauses. */
  channels?: { loop_limit: number };
  /** The folders this project opens in an editor on this machine. */
  editors?: { path: string; editor: string }[];
  /** The trust switch and whether these checks are the accepted ones. */
  trusted?: boolean;
  checks_accepted?: boolean;
}

export interface TodoBoard {
  doing: TodoItem[];
  next: TodoItem[];
  next_total: number;
  done: TodoItem[];
}

export interface UsageResponse {
  connections: UsageConnection[];
  /** The server is reading the sources in the background: ask again shortly. */
  refreshing?: boolean;
}

/** One source of AI context found in the project (`/api/context/scan`). */
export interface ContextItem {
  label: string;
  kind: string;
  size: number;
  guess: string;
  /** `new`, `changed`, `handled`, `skipped` (then `reason` says why) or `survey` (the app itself). */
  state: string;
  reason: string;
}

export interface ContextScan {
  items: ContextItem[];
  /** No memory or context is written yet: the project home offers to gather it. */
  little: boolean;
  /** Files and folders the user added as sources. */
  sources: string[];
}

export interface ContextEstimate {
  sources: number;
  calls: number;
  tokens: number;
  connection: string;
  model: string;
}

export interface ContextRow {
  source: string;
  target: string;
  action: string;
  reason: string;
  hash: string;
}

export interface ContextPlan {
  rows: ContextRow[];
  file: string;
}

export interface ContextResult {
  source: string;
  target: string;
  status: string;
  detail: string;
}
