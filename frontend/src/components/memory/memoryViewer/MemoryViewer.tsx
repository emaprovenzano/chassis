import "./MemoryViewer.scss";
import { useEffect, useState } from "react";
import { fetchMemoryFile, fetchUserMemoryFile } from "@/services/MemoryService";
import type { MemoryFileDetail } from "@/globals/ts/types/ResInterfaces";
import { scopeOf, storePath } from "@/services/MemoryService";
import { chipLabel, factText } from "@/services/MemoryGroupingService";
import { useTranslation } from "react-i18next";
import i18n from "@/libs/lang/i18n";
import Badge, { type BadgeVariant } from "@/components/ui/badge/Badge";
import Tabs from "@/components/ui/tabs/Tabs";
import EmptyState from "@/components/ui/emptyState/EmptyState";
import StatusText from "@/components/ui/statusText/StatusText";
import ViewerHead from "@/components/ui/viewerHead/ViewerHead";

type Mode = "facts" | "raw";

interface Loaded {
  path: string;
  detail: MemoryFileDetail | null;
  error: string | null;
}

const PROVENANCE_VARIANT: Record<string, BadgeVariant> = {
  stated: "accent",
  accepted: "success",
  log: "neutral",
};

export default function MemoryViewer({ path }: { path: string }) {
  const { t } = useTranslation("memory");
  const [loaded, setLoaded] = useState<Loaded | null>(null);
  const [mode, setMode] = useState<Mode>("facts");

  useEffect(() => {
    let active = true;
    const load =
      scopeOf(path) === "user" ? fetchUserMemoryFile : fetchMemoryFile;
    load(storePath(path)).then(
      (detail) => active && setLoaded({ path, detail, error: null }),
      (cause) =>
        active &&
        setLoaded({
          path,
          detail: null,
          error:
            cause instanceof Error
              ? cause.message
              : i18n.t("memory:memoryViewer.failedToLoad"),
        })
    );
    return () => {
      active = false;
    };
  }, [path]);

  const current = loaded?.path === path ? loaded : null;
  const detail = current?.detail ?? null;

  return (
    <div className="viewer">
      <ViewerHead>
        <Tabs
          variant="segmented"
          label={t("shared.memoryView")}
          value={mode}
          onChange={setMode}
          items={[
            {
              id: "facts",
              label: t("memoryViewer.facts"),
              title: t("memoryViewer.factsHint"),
            },
            {
              id: "raw",
              label: t("memoryViewer.raw"),
              title: t("memoryViewer.rawHint"),
            },
          ]}
        />
      </ViewerHead>
      {!current && (
        <EmptyState tone="loading">{t("common:general.loading")}</EmptyState>
      )}
      {current?.error && (
        <StatusText variant="panel-error">{current.error}</StatusText>
      )}
      {detail && mode === "facts" && <FactsList detail={detail} />}
      {detail && mode === "raw" && <pre className="raw">{detail.body}</pre>}
    </div>
  );
}

function FactsList({ detail }: { detail: MemoryFileDetail }) {
  const { t } = useTranslation("memory");
  if (detail.facts.length === 0) {
    return <EmptyState>{t("memoryViewer.noFactsInThis")}</EmptyState>;
  }
  return (
    <ul className="facts" aria-label={t("memoryViewer.facts")}>
      {detail.facts.map((fact) => (
        <li key={fact.line} className="fact">
          <span className="fact-text">{factText(fact.text)}</span>
          {fact.tags.map((tag, index) => (
            <Badge
              key={index}
              variant={PROVENANCE_VARIANT[tag.kind] ?? "neutral"}
              mono
            >
              {chipLabel(tag)}
            </Badge>
          ))}
        </li>
      ))}
    </ul>
  );
}
