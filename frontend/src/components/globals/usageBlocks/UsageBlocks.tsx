import "./UsageBlocks.scss";
import { Coins } from "@phosphor-icons/react";
import type { UsageBlockData, UsageRowData } from "@/services/UsageService";
import { useTranslation } from "react-i18next";
import Card from "@/components/ui/card/Card";

function UsageRow({ row, stale }: { row: UsageRowData; stale: boolean }) {
  const { t } = useTranslation("globals");
  const tone = row.meter?.tone ?? "accent";
  return (
    <div className={`ur${stale ? " stale" : ""}`}>
      <span className="l">{row.label}</span>
      {row.meter ? (
        <div className="meter">
          <b
            className={tone === "accent" ? "" : tone}
            style={{ width: `${Math.max(0, Math.min(100, row.meter.pct))}%` }}
          />
        </div>
      ) : (
        <div />
      )}
      {row.value !== null ? (
        <span className="v">
          {row.value}
          {row.detail && <small>{row.detail}</small>}
        </span>
      ) : (
        <span className="v nodata">{t("usageBlocks.noData")}</span>
      )}
    </div>
  );
}

/** One figure with its name above it: balance, tokens, cost (a block with no limit to fill). */
function UsageStat({ row, stale }: { row: UsageRowData; stale: boolean }) {
  const { t } = useTranslation("globals");
  return (
    <div className={`usage-stat${stale ? " stale" : ""}`}>
      <span className="usage-stat__label">{row.label}</span>
      <span className="usage-stat__value">
        {row.value ?? t("usageBlocks.noData")}
      </span>
    </div>
  );
}

/** The usage figures: one card per provider, with its plan windows, balance or statistics. */
export default function UsageBlocks({ blocks }: { blocks: UsageBlockData[] }) {
  const { t } = useTranslation("globals");
  if (blocks.length === 0) {
    return <p className="usage-blocks__empty">{t("usageBlocks.empty")}</p>;
  }
  return (
    <>
      {blocks.map((block) => {
        const stats = block.rows.every((row) => row.meter === null);
        return (
          <Card
            key={`${block.id}:${block.connection ?? ""}`}
            title={
              <span
                title={
                  block.stale ? t("usageBlocks.lastKnownValue") : undefined
                }
              >
                {block.id === "balance" && (
                  <Coins className="ic" aria-hidden="true" />
                )}{" "}
                {block.title}
              </span>
            }
            hint={t(`usageBlocks.kind.${block.id}`)}
          >
            {stats ? (
              <div className="usage-stats">
                {block.rows.map((row) => (
                  <UsageStat key={row.label} row={row} stale={block.stale} />
                ))}
              </div>
            ) : (
              <div className="usage-blocks">
                {block.rows.map((row) => (
                  <UsageRow key={row.label} row={row} stale={block.stale} />
                ))}
              </div>
            )}
            {block.id === "stats" && block.goMissing && (
              <p className="card__note">
                {t(
                  block.goMissing === "console"
                    ? "usageBlocks.goHint"
                    : "usageBlocks.noGoPlan"
                )}
              </p>
            )}
          </Card>
        );
      })}
    </>
  );
}
