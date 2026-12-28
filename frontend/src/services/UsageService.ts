import type { UsageConnection } from "@/globals/ts/types/DataInterfaces";
import type {
  ConnectionInfo,
  UsageResponse,
} from "@/globals/ts/types/ResInterfaces";
import i18n from "@/libs/lang/i18n";
export { getUsage } from "@/api/UsageApi";

export const USAGE_POLL_MS = 60_000;
export const USAGE_REFRESH_MS = 1_000;
export const USAGE_REFRESH_TRIES = 30;
export const USAGE_WARN_PCT = 60;
export const USAGE_DANGER_PCT = 85;

export type UsageTone = "accent" | "warn" | "danger";

export interface UsageMeterValue {
  /** Used percentage, 0–100. */
  pct: number;
  tone: UsageTone;
}

/** One row of a usage block; ``value === null`` renders the muted "no data" state. */
export interface UsageRowData {
  label: string;
  /** ``null`` hides the meter (values without a known maximum, e.g. balance). */
  meter: UsageMeterValue | null;
  value: string | null;
  detail?: string | null;
  /** The figure alone where ``value`` has words around it ("$4.20" for "$4.20 left"). */
  short?: string;
  /** A window whose reset time has passed: the figure is from before the reset. */
  expired?: boolean;
}

export interface UsageBlockData {
  id: "windows" | "balance" | "stats";
  /** The connection the figures belong to; none while the block is empty. */
  connection?: string;
  title: string;
  stale: boolean;
  rows: UsageRowData[];
  /** A stats block's missing Go windows: the Console login or no Go plan. */
  goMissing?: "console" | "plan" | null;
}

export function meterTone(pct: number): UsageTone {
  if (pct >= USAGE_DANGER_PCT) {
    return "danger";
  }
  if (pct >= USAGE_WARN_PCT) {
    return "warn";
  }
  return "accent";
}

/** ``2h 14m`` / ``3d 6h`` until ``resetsAt``; ``null`` when unparsable. */
export function formatTimeToReset(
  resetsAt: string | null | undefined,
  nowMs: number
): string | null {
  if (!resetsAt) {
    return null;
  }
  const reset = Date.parse(resetsAt);
  if (!Number.isFinite(reset)) {
    return null;
  }
  const minutes = Math.ceil((reset - nowMs) / 60_000);
  if (minutes <= 0) {
    return "now";
  }
  const days = Math.floor(minutes / 1440);
  const hours = Math.floor((minutes % 1440) / 60);
  const rest = minutes % 60;
  if (days > 0) {
    return `${days}d ${hours}h`;
  }
  if (hours > 0) {
    return `${hours}h ${rest}m`;
  }
  return `${rest}m`;
}

const WINDOW_LABELS: Record<string, string> = {
  "other-5h": "settings:usage.otherFiveHours",
  "other-week": "settings:usage.otherWeek",
  week: "settings:usage.week",
  month: "settings:usage.month",
};

function windowLabel(name: string): string {
  const key = WINDOW_LABELS[name.toLowerCase()];
  return key ? i18n.t(key) : name;
}

/** The title of a block: the label the backend sent, else the connection's. */
function blockTitle(
  connections: ConnectionInfo[],
  entry: UsageConnection
): string {
  return (
    entry.label ||
    connections.find((item) => item.id === entry.connection)?.label ||
    entry.connection
  );
}

function windowRow(
  name: string,
  connection: UsageConnection | null,
  nowMs: number
): UsageRowData {
  const window = connection?.windows?.find(
    (candidate) => candidate.name.toLowerCase() === name.toLowerCase()
  );
  if (!window) {
    return { label: windowLabel(name), meter: null, value: null };
  }
  const pct = Math.max(0, Math.min(100, window.used_percentage));
  const reset = window.resets_at ? Date.parse(window.resets_at) : NaN;
  return {
    label: windowLabel(window.name),
    meter: { pct, tone: meterTone(pct) },
    value: `${Math.round(pct)}%`,
    detail: formatTimeToReset(window.resets_at, nowMs),
    expired: Number.isFinite(reset) && reset <= nowMs,
  };
}

const DEFAULT_WINDOWS = ["5h", "week"];

/** Turn the API payload into one block per connection kind the backend sent (none: no blocks). */
export function buildUsageBlocks(
  usage: UsageResponse | null,
  connections: ConnectionInfo[],
  nowMs: number
): UsageBlockData[] {
  const list = usage?.connections ?? [];
  const windowsConnections = list.filter((item) => item.kind === "windows");
  const balanceConnection = list.find((item) => item.kind === "balance");
  const statsConnection = list.find((item) => item.kind === "stats");
  const blocks: UsageBlockData[] = [];

  for (const windowsConnection of windowsConnections) {
    const windowRows = DEFAULT_WINDOWS.map((name) =>
      windowRow(name, windowsConnection, nowMs)
    );
    for (const window of windowsConnection.windows ?? []) {
      if (!DEFAULT_WINDOWS.includes(window.name.toLowerCase())) {
        windowRows.push(windowRow(window.name, windowsConnection, nowMs));
      }
    }
    blocks.push({
      id: "windows",
      title: blockTitle(connections, windowsConnection),
      connection: windowsConnection.connection,
      stale: Boolean(windowsConnection.stale),
      rows: windowRows,
    });
  }

  if (balanceConnection) {
    const balance = balanceConnection.balance_usd;
    blocks.push({
      id: "balance",
      title: blockTitle(connections, balanceConnection),
      connection: balanceConnection.connection,
      stale: Boolean(balanceConnection.stale),
      rows: [
        {
          label: i18n.t("settings:usage.balance"),
          meter: null,
          value:
            typeof balance === "number" && Number.isFinite(balance)
              ? i18n.t("settings:usage.left", { amount: balance.toFixed(2) })
              : null,
          short:
            typeof balance === "number" && Number.isFinite(balance)
              ? `$${balance.toFixed(2)}`
              : undefined,
        },
      ],
    });
  }

  if (statsConnection) {
    blocks.push({
      id: "stats",
      title: blockTitle(connections, statsConnection),
      connection: statsConnection.connection,
      stale: Boolean(statsConnection.stale),
      goMissing: statsConnection.go_missing ?? null,
      rows: [
        {
          label: i18n.t("common:general.sessions"),
          meter: null,
          value: count(statsConnection.sessions),
        },
        {
          label: i18n.t("settings:usage.tokens"),
          meter: null,
          value: tokens(statsConnection.tokens_in, statsConnection.tokens_out),
        },
        {
          label: i18n.t("settings:usage.cost"),
          meter: null,
          value:
            typeof statsConnection.cost_usd === "number" &&
            Number.isFinite(statsConnection.cost_usd)
              ? `$${statsConnection.cost_usd.toFixed(2)}`
              : null,
        },
      ],
    });
  }
  return blocks;
}

/** A count as a row value, or null when the report did not carry it. */
function count(value: number | null | undefined): string | null {
  return typeof value === "number" && Number.isFinite(value)
    ? String(value)
    : null;
}

/** "12.3k in · 4.5k out", or null when neither is known. */
function tokens(
  input: number | null | undefined,
  output: number | null | undefined
): string | null {
  const parts: string[] = [];
  if (typeof input === "number" && Number.isFinite(input)) {
    parts.push(i18n.t("settings:usage.tokensIn", { n: compact(input) }));
  }
  if (typeof output === "number" && Number.isFinite(output)) {
    parts.push(i18n.t("settings:usage.tokensOut", { n: compact(output) }));
  }
  return parts.length > 0 ? parts.join(" · ") : null;
}

function compact(value: number): string {
  if (value >= 1_000_000) {
    return `${(value / 1_000_000).toFixed(1)}M`;
  }
  if (value >= 1_000) {
    return `${(value / 1_000).toFixed(1)}k`;
  }
  return String(value);
}

/** What the collapsed footer shows: the figure alone, and which connection and window it is. */
export interface UsageSummary {
  /** The block (connection) the figure belongs to. */
  title: string;
  kind: UsageBlockData["id"];
  /** The window ("5h") or "Balance"; empty for a connection that has no limit to show. */
  label: string;
  /** The visible text: the percentage of the window, the balance amount; none for a stats connection. */
  text: string | null;
  /** The ring: filled for a window, empty otherwise. */
  meter: UsageMeterValue | null;
}

/**
 * The figure the footer shows: the one of the open session's own connection, whatever its kind. A
 * window gives its percentage, a balance its amount, a stats connection (sessions, tokens, no limit)
 * an empty ring and no text. ``null`` with no session open, or when its connection has no figure:
 * never another provider's number.
 */
export function summaryRow(
  blocks: UsageBlockData[],
  activeConnection: string | null = null
): UsageSummary | null {
  const block = activeConnection
    ? blocks.find((item) => item.connection === activeConnection)
    : undefined;
  if (!block) {
    return null;
  }
  if (block.id === "stats") {
    return {
      title: block.title,
      kind: block.id,
      label: "",
      text: null,
      meter: null,
    };
  }
  // a plan with windows always shows its first one (5h); past its reset, a dash until new data
  const row =
    block.id === "windows"
      ? block.rows.slice(0, 1).find((item) => item.value !== null)
      : block.rows.find((item) => item.value !== null);
  if (!row) {
    return null;
  }
  return {
    title: block.title,
    kind: block.id,
    label: row.label,
    text: row.expired ? "—" : (row.short ?? row.value),
    meter: row.expired ? null : row.meter,
  };
}

/** The figure of ``summaryRow`` with its owner in words (``Claude Max · 5h 33%``), or a dash. */
export function summaryOf(
  blocks: UsageBlockData[],
  activeConnection: string | null = null
): string {
  const row = summaryRow(blocks, activeConnection);
  if (!row) {
    return "—";
  }
  return [row.title, [row.label, row.text].filter(Boolean).join(" ")]
    .filter(Boolean)
    .join(" · ");
}
