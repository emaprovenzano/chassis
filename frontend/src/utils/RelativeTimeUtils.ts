import i18n from "@/libs/lang/i18n";

/** Short relative time ("just now", "5m ago", "3h ago", "2d ago"); falls back to the date after 30 days. */
export function relativeTime(iso: string, now: number = Date.now()): string {
  const then = Date.parse(iso);
  if (Number.isNaN(then)) {
    return iso.slice(0, 10);
  }
  const seconds = Math.max(0, Math.floor((now - then) / 1000));
  if (seconds < 60) return i18n.t("common:relativeTime.justNow");
  const minutes = Math.floor(seconds / 60);
  if (minutes < 60)
    return i18n.t("common:relativeTime.minutesAgo", { n: minutes });
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return i18n.t("common:relativeTime.hoursAgo", { n: hours });
  const days = Math.floor(hours / 24);
  if (days < 30) return i18n.t("common:relativeTime.daysAgo", { n: days });
  return iso.slice(0, 10);
}
