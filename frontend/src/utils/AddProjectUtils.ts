import type { InitPlan } from "@/globals/ts/types/ResInterfaces";

export type Step =
  "folder" | "decide" | "rules" | "memory" | "trust" | "confirm" | "done";

/** What there is to decide before the confirmation: a broad folder. */
function needsDecision(plan: InitPlan): boolean {
  return Boolean(plan.broad);
}

/** The screens of this folder, in order: a step with nothing to ask is left out. */
export function sequence(plan: InitPlan | null, canImport: boolean): Step[] {
  if (!plan) {
    return ["folder"];
  }
  return [
    "folder",
    ...(needsDecision(plan) ? (["decide"] as const) : []),
    ...(plan.needs_conventions ? (["rules"] as const) : []),
    ...(canImport ? (["memory"] as const) : []),
    // Always, even for an empty folder: the person is asked for every new project.
    "trust",
    "confirm",
    "done",
  ];
}
