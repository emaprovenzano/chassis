import type { LoginList, RevokedCount } from "@/globals/ts/types/ResInterfaces";
import { apiDelete, apiGet, apiPost } from "./config/apiClient";

/** The signed-in windows and browsers. */
export function fetchLogins(): Promise<LoginList> {
  return apiGet<LoginList>("/api/logins");
}

/** End one signed-in window or browser; its next request gets 401. */
export function revokeLogin(id: string): Promise<void> {
  return apiDelete<void>(`/api/logins/${encodeURIComponent(id)}`);
}

/** End every session but this one. */
export function revokeOtherLogins(): Promise<RevokedCount> {
  return apiPost<RevokedCount>("/api/logins/revoke-others");
}
