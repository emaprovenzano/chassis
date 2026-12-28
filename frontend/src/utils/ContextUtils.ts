import type { RunSummary } from "@/globals/ts/types/ResInterfaces";

export type ContextTone = "accent" | "warn" | "danger";

export interface ContextUsage {
  used: number;
  window: number;
  pct: number;
  tone: ContextTone;
  label: string;
}

function trim(value: number): string {
  return value >= 10
    ? String(Math.round(value))
    : value.toFixed(1).replace(/\.0$/, "");
}

/** ``48k``, ``1.5M``; small counts stay plain. */
export function formatTokens(count: number): string {
  if (count >= 1_000_000) {
    return `${trim(count / 1_000_000)}M`;
  }
  if (count >= 1000) {
    return `${trim(count / 1000)}k`;
  }
  return String(Math.round(count));
}

/** Warn from 70 %, danger from 90 %. */
export function contextTone(pct: number): ContextTone {
  if (pct >= 90) {
    return "danger";
  }
  return pct >= 70 ? "warn" : "accent";
}

/** Composer meter data, or ``null`` while the backend does not know the usage. */
export function contextUsage(summary: RunSummary): ContextUsage | null {
  const used = summary.context_tokens;
  const window = summary.context_window;
  if (
    typeof used !== "number" ||
    typeof window !== "number" ||
    window <= 0 ||
    used < 0
  ) {
    return null;
  }
  const pct = (used / window) * 100;
  return {
    used,
    window,
    pct,
    tone: contextTone(pct),
    label: `ctx ${formatTokens(used)} / ${formatTokens(window)} · ${Math.round(pct)}%`,
  };
}
