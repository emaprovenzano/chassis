import "./SyncBar.scss";
import { useCallback, useEffect, useState } from "react";
import { fetchSync, pushStore } from "@/services/MemoryService";
import type { SyncStatus } from "@/globals/ts/types/DataInterfaces";
import type { SyncOverview } from "@/globals/ts/types/ResInterfaces";
import { currentProjectId } from "@/services/RouteService";
import { useTranslation } from "react-i18next";
import LocalOnlyLine from "@/components/memory/localOnlyLine/LocalOnlyLine";
import Banner from "@/components/ui/banner/Banner";
import Button from "@/components/ui/button/Button";
import StatusText from "@/components/ui/statusText/StatusText";

interface RowProps {
  label: string;
  target: string;
  status: SyncStatus | null | undefined;
  onDone: () => void;
}

function SyncRow({ label, target, status, onDone }: RowProps) {
  const { t } = useTranslation("memory");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  // No remote: nothing to push; the "only on this machine" line says so.
  if (!status || !status.repo || !status.remote) {
    return null;
  }
  const count = status.unpushed ?? 0;
  const diverged = status.diverged ?? null;
  async function push() {
    setBusy(true);
    setError(null);
    try {
      const result = await pushStore(target);
      if (!result.ok && !result.diverged) {
        setError(result.error ?? t("syncBar.pushFailed"));
      }
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "push failed");
    } finally {
      setBusy(false);
      onDone();
    }
  }
  return (
    <div className="sync-row">
      <span>
        {label}:{" "}
        {count === 0
          ? t("syncBar.upToDate")
          : t("syncBar.commitsNotPushed", { n: count })}
      </span>
      <Button
        size="sm"
        disabled={busy || count === 0}
        onClick={() => void push()}
      >
        {t("common:general.push")}
      </Button>
      {error && (
        <StatusText variant="form-error" as="span" role="alert">
          {error}
        </StatusText>
      )}
      {!error && status.auto_error && !diverged && (
        <StatusText variant="form-error" as="span" role="alert">
          {t("syncBar.autoPushFailed", { error: status.auto_error })}
        </StatusText>
      )}
      {diverged && (
        <Banner variant="warn" role="alert">
          {t("syncBar.diverged", {
            store: label,
            ahead: diverged.ahead,
            behind: diverged.behind,
          })}
        </Banner>
      )}
    </div>
  );
}

/**
 * The status area at the bottom of History: per store the commits not pushed and a Push button, and
 * one line for the stores that live only on this machine.
 */
export default function SyncBar({
  tick,
  onAddRemote,
}: {
  tick: number;
  onAddRemote?: () => void;
}) {
  const { t } = useTranslation("memory");
  const [overview, setOverview] = useState<SyncOverview | null>(null);
  const [reload, setReload] = useState(0);
  const projectId = currentProjectId();
  const refresh = useCallback(() => setReload((value) => value + 1), []);
  useEffect(() => {
    let active = true;
    fetchSync().then(
      (data) => active && setOverview(data),
      () => active && setOverview(null)
    );
    return () => {
      active = false;
    };
  }, [tick, reload]);
  if (!overview) {
    return null;
  }
  if (
    !overview.user?.repo &&
    !(projectId && overview.projects[projectId]?.repo)
  ) {
    return null;
  }
  return (
    <div className="sync-bar">
      <SyncRow
        label={t("common:general.userMemory")}
        target="user"
        status={overview.user}
        onDone={refresh}
      />
      {projectId && (
        <SyncRow
          label={t("syncBar.projectMemory")}
          target={projectId}
          status={overview.projects[projectId]}
          onDone={refresh}
        />
      )}
      <LocalOnlyLine
        overview={overview}
        projectId={projectId}
        onAddRemote={onAddRemote}
      />
    </div>
  );
}
