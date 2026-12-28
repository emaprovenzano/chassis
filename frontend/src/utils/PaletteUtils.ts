import type { DisplayStatus } from "@/globals/ts/types/DataInterfaces";

/** One row of a palette source; extra sources (files, memory) reuse this shape. */
export interface PaletteItem {
  id: string;
  /** Primary mono label, e.g. a task id or file path. */
  title: string;
  /** Secondary line, e.g. ``now`` or a title. */
  subtitle?: string | null;
  status?: DisplayStatus | null;
  /** Opening a run result delegates to the palette's run handler. */
  runId?: string | null;
  onOpen?: () => void;
  /** Key under which opening this item is tracked as a recent (see recents.ts). */
  recentKey?: string;
  /** All searchable text for this item; title/subtitle are searched too. */
  searchText: string;
}

/** A named result group; Files and Memory are other sources. */
export interface PaletteSource {
  id: string;
  label: string;
  items: PaletteItem[];
}

export interface PaletteGroup {
  source: PaletteSource;
  items: PaletteItem[];
}

/**
 * Substring beats subsequence beats nothing; the score only ranks results,
 * so a simple fuzzy match is enough for the palette.
 */
export function scoreText(text: string, query: string): number | null {
  const haystack = text.toLowerCase();
  const needle = query.toLowerCase();
  if (!needle) {
    return 0;
  }
  if (haystack === needle) {
    return 100;
  }
  const index = haystack.indexOf(needle);
  if (index >= 0) {
    return 60 - Math.min(index, 40) / 10;
  }
  let position = 0;
  let gaps = 0;
  for (const char of needle) {
    const next = haystack.indexOf(char, position);
    if (next < 0) {
      return null;
    }
    gaps += next - position;
    position = next + 1;
  }
  // Reject scattered matches that span unrelated fields (e.g. "S-00004a" in a
  // searchText holding task + model + connection).
  if (gaps > needle.length * 2 + 4) {
    return null;
  }
  return 30 - Math.min(gaps, 25) / 10;
}

function itemScore(item: PaletteItem, token: string): number | null {
  let best: number | null = null;
  for (const field of [item.title, item.subtitle ?? "", item.searchText]) {
    const score = scoreText(field, token);
    if (score !== null && (best === null || score > best)) {
      best = score;
    }
  }
  return best;
}

/** Score an item against whitespace-separated query tokens; every token must match. */
export function scoreItem(item: PaletteItem, query: string): number | null {
  const tokens = query.trim().toLowerCase().split(/\s+/).filter(Boolean);
  if (tokens.length === 0) {
    return 0;
  }
  let total = 0;
  for (const token of tokens) {
    const score = itemScore(item, token);
    if (score === null) {
      return null;
    }
    total += score;
  }
  return total;
}

/** Filter every source, keeping groups (empty groups are dropped). */
export function searchSources(
  sources: PaletteSource[],
  query: string,
  limit = 5
): PaletteGroup[] {
  return sources
    .map((source) => {
      const ranked = source.items
        .map((item) => ({ item, score: scoreItem(item, query) }))
        .filter(
          (entry): entry is { item: PaletteItem; score: number } =>
            entry.score !== null
        )
        .sort((left, right) => right.score - left.score)
        .slice(0, limit)
        .map((entry) => entry.item);
      return { source, items: ranked };
    })
    .filter((group) => group.items.length > 0);
}
