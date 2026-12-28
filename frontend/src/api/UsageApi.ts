import type { UsageResponse } from "@/globals/ts/types/ResInterfaces";
import { apiGet } from "./config/apiClient";

export function getUsage(): Promise<UsageResponse> {
  return apiGet<UsageResponse>("/api/usage");
}
