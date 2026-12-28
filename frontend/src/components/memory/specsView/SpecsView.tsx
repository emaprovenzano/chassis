import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { fetchMemorySpecs } from "@/services/MemoryService";
import type { SpecEntry } from "@/globals/ts/types/ResInterfaces";
import Badge, { type BadgeVariant } from "@/components/ui/badge/Badge";
import EmptyState from "@/components/ui/emptyState/EmptyState";
import StatusText from "@/components/ui/statusText/StatusText";

const STATUS_VARIANT: Record<string, BadgeVariant> = {
  open: "attention",
  draft: "neutral",
  done: "success",
};

/** The project's specs as `specs/INDEX.md` lists them: id, title, status, file. Read only. */
export default function SpecsView({ tick }: { tick: number }) {
  const { t } = useTranslation("memory");
  const [specs, setSpecs] = useState<SpecEntry[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    fetchMemorySpecs().then(
      (list) => {
        if (active) {
          setSpecs(list);
          setError(null);
        }
      },
      (cause) =>
        active &&
        setError(
          cause instanceof Error && cause.message
            ? cause.message
            : t("specsView.failedToLoad")
        )
    );
    return () => {
      active = false;
    };
  }, [tick, t]);

  return (
    <div className="mem-view">
      {error && <StatusText variant="panel-error">{error}</StatusText>}
      {!specs && !error && (
        <EmptyState tone="loading">{t("common:general.loading")}</EmptyState>
      )}
      {specs?.length === 0 && (
        <p className="mem-empty">{t("specsView.empty")}</p>
      )}
      <ul className="mem-list" aria-label={t("specsView.specs")}>
        {specs?.map((spec) => (
          <li key={spec.id} className="mem-item">
            <div className="mem-line">
              <span className="mem-subject">
                <span className="mono">{spec.id}</span> {spec.title}
              </span>
              <Badge variant={STATUS_VARIANT[spec.status] ?? "neutral"}>
                {t(`specsView.status_${spec.status}`, {
                  defaultValue: spec.status,
                })}
              </Badge>
            </div>
            {spec.file && (
              <div className="mem-meta">
                <span className="mem-file-name mono" title={spec.file}>
                  {spec.file}
                </span>
              </div>
            )}
          </li>
        ))}
      </ul>
    </div>
  );
}
