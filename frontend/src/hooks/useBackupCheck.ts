import { useCallback, useState } from "react";
import { checkBackup } from "@/services/MemoryService";

type Check =
  | { kind: "idle" }
  | { kind: "checking" }
  | { kind: "ok" }
  | { kind: "error"; reason: string };

/**
 * Whether the backup repository answers with the user's own git login, asked of the
 * server. `run` resolves to `ok` when the address is empty (the field is optional) or reachable;
 * when it is not, `reason` says why (the same code the field translates).
 */
export function useBackupCheck() {
  const [state, setState] = useState<Check>({ kind: "idle" });
  const reset = useCallback(() => setState({ kind: "idle" }), []);
  const run = useCallback(
    async (url: string): Promise<{ ok: boolean; reason?: string }> => {
      if (!url.trim()) {
        setState({ kind: "idle" });
        return { ok: true };
      }
      setState({ kind: "checking" });
      try {
        const found = await checkBackup(url.trim());
        const reason = found.ok ? undefined : (found.reason ?? "failed");
        setState(
          found.ok
            ? { kind: "ok" }
            : { kind: "error", reason: reason ?? "failed" }
        );
        return { ok: found.ok, reason };
      } catch {
        setState({ kind: "error", reason: "failed" });
        return { ok: false, reason: "failed" };
      }
    },
    []
  );
  return { state, run, reset };
}

export type BackupCheck = ReturnType<typeof useBackupCheck>;
