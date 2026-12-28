import { useCallback, useEffect, useState } from "react";
import {
  fetchMemoryExternal,
  fetchUserExternal,
  undoMemoryCommit,
  undoUserCommit,
} from "@/services/MemoryService";
import type {
  ExternalState,
  MemoryScope,
} from "@/globals/ts/types/DataInterfaces";
import { useTranslation } from "react-i18next";
import Button from "@/components/ui/button/Button";
import SectionLabel from "@/components/ui/sectionLabel/SectionLabel";
import StatusText from "@/components/ui/statusText/StatusText";
import { memoryFilePath } from "@/utils/MemoryPathUtils";
import { clockTime } from "@/utils/DayGroupUtils";
import FileLinks from "@/components/memory/fileLinks/FileLinks";

const SEEN_KEY = "chassis.memory.externalSeen";
const SEEN_MAX = 200;
const EMPTY: ExternalState = { edits: [], refused: [] };

function loadSeen(): string[] {
  try {
    const raw = JSON.parse(window.localStorage.getItem(SEEN_KEY) ?? "[]");
    return Array.isArray(raw) ? raw.filter((x) => typeof x === "string") : [];
  } catch {
    return [];
  }
}

function saveSeen(list: string[]): void {
  try {
    window.localStorage.setItem(
      SEEN_KEY,
      JSON.stringify(list.slice(-SEEN_MAX))
    );
  } catch {
    // The notice then comes back on the next load.
  }
}

interface ExternalEditsProps {
  tick: number;
  /** Which store's edits to show; ``all`` shows both. */
  scope?: MemoryScope | "all";
  /** Called after an undo, so the memory index reloads. */
  onUndone: () => void;
  onOpenMemory: (path: string) => void;
}

/**
 * "To review" at the top of History: files changed outside chassis (an editor, Bash). Chassis
 * committed them; each edit shows once, with Undo or Keep. A file with a secret is not committed and
 * is named until the user fixes it.
 */
export default function ExternalEdits({
  tick,
  scope: filter = "all",
  onUndone,
  onOpenMemory,
}: ExternalEditsProps) {
  const { t } = useTranslation("memory");
  const [state, setState] = useState<Record<MemoryScope, ExternalState>>({
    project: EMPTY,
    user: EMPTY,
  });
  const [seen, setSeen] = useState<string[]>(loadSeen);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(() => {
    let active = true;
    const keep = (scope: MemoryScope) => (data: ExternalState) =>
      active &&
      setState((current) => ({
        ...current,
        [scope]: {
          edits: Array.isArray(data?.edits) ? data.edits : [],
          refused: Array.isArray(data?.refused) ? data.refused : [],
        },
      }));
    const none = (scope: MemoryScope) => () =>
      active && setState((current) => ({ ...current, [scope]: EMPTY }));
    fetchMemoryExternal().then(keep("project"), none("project"));
    fetchUserExternal().then(keep("user"), none("user"));
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => load(), [load, tick]);

  function dismiss(sha: string) {
    const next = [...seen, sha];
    setSeen(next);
    saveSeen(next);
  }

  async function undo(scope: MemoryScope, sha: string) {
    setError(null);
    try {
      await (scope === "user" ? undoUserCommit : undoMemoryCommit)(sha);
      dismiss(sha);
      onUndone();
      load();
    } catch (cause) {
      setError(
        cause instanceof Error ? cause.message : t("external.undoFailed")
      );
    }
  }

  const scopes = (["project", "user"] as MemoryScope[]).filter(
    (scope) => filter === "all" || filter === scope
  );
  const items = scopes.flatMap((scope) => [
    ...state[scope].refused.map((file) => ({
      key: `refused:${scope}:${file}`,
      node: (
        <div className="mem-review__row" role="alert">
          <span className="mem-review__text">
            {t("external.refused", { file })}
          </span>
        </div>
      ),
    })),
    ...state[scope].edits
      .filter((edit) => !seen.includes(edit.sha))
      .map((edit) => ({
        key: edit.sha,
        node: (
          <div className="mem-review__row" role="note">
            <span className="mem-review__time">{clockTime(edit.date)}</span>
            <div className="mem-review__text">
              <span>{t("external.changed", { count: edit.files.length })}</span>
              <FileLinks
                paths={edit.files.map((file) => memoryFilePath(scope, file))}
                onOpen={onOpenMemory}
              />
            </div>
            <div className="mem-review__actions">
              {edit.undoable && (
                <Button size="sm" onClick={() => void undo(scope, edit.sha)}>
                  {t("historyView.undo")}
                </Button>
              )}
              <Button
                variant="ghost"
                size="sm"
                onClick={() => dismiss(edit.sha)}
              >
                {t("external.keep")}
              </Button>
            </div>
          </div>
        ),
      })),
  ]);
  if (items.length === 0 && !error) return null;
  return (
    <section className="mem-review" aria-label={t("external.review")}>
      <SectionLabel inList>
        {t("external.review")} · {items.length}
      </SectionLabel>
      {items.map((item) => (
        <div key={item.key}>{item.node}</div>
      ))}
      {error && (
        <StatusText variant="panel-error" role="alert">
          {error}
        </StatusText>
      )}
    </section>
  );
}
