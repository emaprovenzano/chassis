import i18n from "@/libs/lang/i18n";

export interface DayGroup<T> {
  /** Local calendar day, `YYYY-MM-DD`. */
  day: string;
  items: T[];
}

function dayOf(date: Date): string {
  const month = String(date.getMonth() + 1).padStart(2, "0");
  const day = String(date.getDate()).padStart(2, "0");
  return `${date.getFullYear()}-${month}-${day}`;
}

/** Groups items already sorted newest first by the local day of `iso(item)`. */
export function groupByDay<T>(
  items: T[],
  iso: (item: T) => string
): DayGroup<T>[] {
  const groups: DayGroup<T>[] = [];
  for (const item of items) {
    const day = dayOf(new Date(iso(item)));
    const last = groups[groups.length - 1];
    if (last && last.day === day) last.items.push(item);
    else groups.push({ day, items: [item] });
  }
  return groups;
}

/** `today`, `yesterday`, or `other` (the caller formats the date) for a `groupByDay` day. */
export function dayKind(
  day: string,
  now: Date = new Date()
): "today" | "yesterday" | "other" {
  if (day === dayOf(now)) return "today";
  const before = new Date(now);
  before.setDate(before.getDate() - 1);
  return day === dayOf(before) ? "yesterday" : "other";
}

/** The time of day of an ISO date, in the UI language (`12:41`). */
export function clockTime(iso: string): string {
  return new Date(iso).toLocaleTimeString(i18n.language, {
    hour: "2-digit",
    minute: "2-digit",
  });
}

/** A day heading: Today, Yesterday, or the date in the UI language. */
export function dayLabel(day: string, now: Date = new Date()): string {
  const kind = dayKind(day, now);
  if (kind !== "other") return i18n.t(`memory:historyView.${kind}`);
  const [year, month, date] = day.split("-").map(Number);
  return new Date(year, month - 1, date).toLocaleDateString(i18n.language, {
    day: "numeric",
    month: "long",
    ...(year === now.getFullYear() ? {} : { year: "numeric" }),
  });
}
