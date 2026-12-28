export type LoginState = "ok" | "signed_out" | "expired" | "unknown";

/** The login state a harness row carries; anything missing or odd is `unknown`, never `ok`. */
export function loginStateOf(row: { login_state?: string | null }): LoginState {
  const state = row.login_state;
  return state === "ok" || state === "signed_out" || state === "expired"
    ? state
    : "unknown";
}

/** A login that must be renewed before the agent can be used. */
export function loginBlocked(state: LoginState): boolean {
  return state === "signed_out" || state === "expired";
}
