import type {
  ContextEstimate,
  ContextPlan,
  ContextResult,
  ContextScan,
} from "@/globals/ts/types/ResInterfaces";
import { apiGet, apiPost, apiPut } from "./config/apiClient";

export function fetchContextScan(): Promise<ContextScan> {
  return apiGet<ContextScan>("/api/context/scan");
}

/** What the plan would cost in tokens; it calls no model. */
export function estimateContextPlan(): Promise<ContextEstimate> {
  return apiPost<ContextEstimate>("/api/context/plan/estimate", {});
}

export function makeContextPlan(): Promise<ContextPlan> {
  return apiPost<ContextPlan>("/api/context/plan", {});
}

/** What applying the plan would cost in tokens; it calls no model. */
export function estimateContextApply(): Promise<ContextEstimate> {
  return apiGet<ContextEstimate>("/api/context/apply/estimate");
}

export function applyContextPlan(): Promise<{ results: ContextResult[] }> {
  return apiPost<{ results: ContextResult[] }>("/api/context/apply");
}

/** Replace the files and folders the user adds as sources; a path that is not there is refused. */
export function saveContextSources(
  paths: string[]
): Promise<{ sources: string[] }> {
  return apiPut<{ sources: string[] }>("/api/context/sources", { paths });
}
