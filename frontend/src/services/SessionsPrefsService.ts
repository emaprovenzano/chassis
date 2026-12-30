import type { PermissionMode } from "@/globals/ts/types/DataInterfaces";
import i18n from "@/libs/lang/i18n";

export const PERMISSION_MODES: readonly PermissionMode[] = [
  "default",
  "acceptEdits",
  "auto",
];

function isMode(value: unknown): value is PermissionMode {
  return (
    typeof value === "string" &&
    (PERMISSION_MODES as readonly string[]).includes(value)
  );
}

const MODE_LABELS: Record<PermissionMode, string> = {
  default: "sessions:sessionsPrefs.ask",
  acceptEdits: "sessions:sessionsPrefs.acceptEdits",
  auto: "sessions:sessionsPrefs.auto",
};

const MODE_HINTS: Record<Exclude<PermissionMode, "auto">, string> = {
  default: "sessions:sessionsPrefs.askBeforeEditsAnd",
  acceptEdits: "sessions:sessionsPrefs.autoApproveFileEdits",
};

export function permissionModeHint(
  mode: PermissionMode,
  autoReview = false
): string {
  if (mode === "auto") {
    return i18n.t(
      autoReview
        ? "sessions:sessionsPrefs.autoReviewed"
        : "sessions:sessionsPrefs.autoNeverAsks"
    );
  }
  return i18n.t(MODE_HINTS[mode]);
}

export function permissionModeLabel(mode: PermissionMode): string {
  return i18n.t(MODE_LABELS[mode]);
}

export function permissionModeFrom(
  value: string | null | undefined
): PermissionMode {
  return isMode(value) ? value : "default";
}
