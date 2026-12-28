/** Model names that say "small and cheap"; the first hint that matches wins (as the backend does). */
const CHEAP_HINTS = ["haiku", "mini", "flash", "lite", "small", "nano"];

/** Effort level names from the lowest up. */
const EFFORT_ORDER = [
  "none",
  "minimal",
  "low",
  "medium",
  "high",
  "xhigh",
  "max",
];

/** The cheapest model of a connection: what the extraction picks when nobody chose one. */
export function cheapestModel(models: string[]): string {
  for (const hint of CHEAP_HINTS) {
    const found = models.find((model) => model.toLowerCase().includes(hint));
    if (found) return found;
  }
  return models[0] ?? "";
}

/** The lowest effort a model offers, or null when it has none (or only "default"). */
export function lowestEffort(levels: string[] | undefined): string | null {
  const known = (levels ?? []).filter((level) => EFFORT_ORDER.includes(level));
  if (known.length > 0) {
    return known.reduce((low, level) =>
      EFFORT_ORDER.indexOf(level) < EFFORT_ORDER.indexOf(low) ? level : low
    );
  }
  return (levels ?? []).find((level) => level !== "default") ?? null;
}
