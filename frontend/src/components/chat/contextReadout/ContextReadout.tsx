import "./ContextReadout.scss";
import type { RunSummary } from "@/globals/ts/types/ResInterfaces";
import { formatRowCost } from "@/services/RunsService";
import { useTranslation } from "react-i18next";
import Tooltip from "@/components/ui/tooltip/Tooltip";
import { contextUsage, formatTokens } from "@/utils/ContextUtils";

/**
 * The context of a conversation as a small completion bar and its percentage: the numbers behind it
 * (tokens, turns, estimated cost) are in the tooltip, on hover and on keyboard focus.
 */
export default function ContextReadout({ summary }: { summary: RunSummary }) {
  const { t } = useTranslation("chat");
  const ctx = contextUsage(summary);
  if (!ctx) {
    return null;
  }
  const turns =
    summary.num_turns === null
      ? null
      : t("contextReadout.turn", { count: summary.num_turns });
  const cost = formatRowCost(summary.cost_usd);
  const detail = [turns, cost].filter(Boolean).join(" · ");
  const tokens = `ctx ${formatTokens(ctx.used)} / ${formatTokens(ctx.window)}`;
  return (
    <Tooltip
      align="end"
      content={
        <>
          <span className="mono">{tokens}</span>
          {detail && <span className="ctx-tip__detail">{detail}</span>}
        </>
      }
    >
      <button
        type="button"
        className="ctx-readout"
        data-tone={ctx.tone}
        aria-label={`${t("contextReadout.contextUsed")}: ${tokens}${detail ? ` · ${detail}` : ""}`}
      >
        <span className="meter" aria-hidden="true">
          <b
            className={ctx.tone === "accent" ? undefined : ctx.tone}
            style={{ width: `${Math.max(0, Math.min(100, ctx.pct))}%` }}
          />
        </span>
        {Math.round(ctx.pct)}%
      </button>
    </Tooltip>
  );
}
