import type {
  Appearance,
  NoteStatus,
  PermissionMode,
} from "@/globals/ts/types/DataInterfaces";

export interface ResumeRequest {
  kind?: "reasoning" | "worker";
  takeover?: boolean;
}

export interface AddOptions {
  allowBroad?: boolean;
  newRepo?: boolean;
  /** The backup branch chosen in the import menu: a new `.chassis/` is restored from it, one
   * that is already there is imported over it (the Settings rules). */
  restore?: string;
  /** Replace a memory that already has content (it stays as a `before-import-<date>` branch). */
  confirm?: boolean;
  /** The name of the new project: required when the folder is a copy of a registered one. */
  name?: string;
  /** The person said yes to adding a copied folder as a new project. */
  copyConfirmed?: boolean;
  git?: Record<string, string>;
  checks?: { repo: string; cmd: string }[];
  /** The person trusts the folder (every new project is asked). */
  trusted?: boolean;
}

/** Where a key lives: the OS keyring (by connection id) or a command the user wrote. */
export interface SecretRef {
  keyring?: string;
  command?: string;
  /** The variable of the user's shell: chassis stores the command that prints it. */
  env_name?: string | null;
}

export interface ConnectionDraft {
  id?: string | null;
  label?: string | null;
  harness?: string | null;
  models?: string[];
  /** Claude Code only: another API server. */
  endpoint?: string | null;
  secret?: SecretRef | null;
  /** The key the user pasted: stored in the keyring, never returned. */
  key?: string | null;
  /** Adding: an id that already exists is refused. */
  new_connection?: boolean;
  /** Default for a new session; an empty string clears it. */
  default_model?: string | null;
  default_effort?: string | null;
}

export interface CreateSessionRequest {
  /** The session kind; a worker when omitted. */
  kind?: "reasoning" | "worker";
  connection?: string;
  model?: string;
  /** A Claude level name, or a value the ACP model advertises. */
  effort?: string;
  permission_mode?: PermissionMode;
  title?: string;
}

export interface ReopenRequest {
  takeover?: boolean;
}

/** What a write may carry: the appearance only. */
export type SettingsPatch = {
  appearance?: Appearance;
};

export type ProjectConventionsPatch = {
  git?: Record<string, string>;
  checks?: { repo: string; cmd: string }[];
  channels?: { loop_limit: number };
  /** The folders this project opens in an editor on this machine. */
  editors?: { path: string; editor: string }[];
};

export interface StagingQuery {
  status?: NoteStatus;
  limit?: number;
  before_id?: number;
}
