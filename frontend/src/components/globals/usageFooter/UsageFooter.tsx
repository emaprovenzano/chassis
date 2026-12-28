import "./UsageFooter.scss";
import { Brain, ChatsCircle, Gear } from "@phosphor-icons/react";
import type { ConnectionInfo } from "@/globals/ts/types/ResInterfaces";
import { summaryRow, summaryOf, type UsageTone } from "@/services/UsageService";
import { useUsage } from "@/hooks/useUsage";
import { useTranslation } from "react-i18next";
import Badge from "@/components/ui/badge/Badge";
import IconButton from "@/components/ui/iconButton/IconButton";
import Tooltip from "@/components/ui/tooltip/Tooltip";

export interface UsageFooterProps {
  /** Connection catalog, used for the block labels. */
  connections?: ConnectionInfo[];
  /** Connection of the open session: the line shows its figure, an empty ring without one. */
  activeConnection?: string | null;
  /** There is a live session: only then can the figures change, so only then poll. */
  busy?: boolean;
  /** Opens the Usage section of Settings. */
  onOpen: () => void;
  /** Notes waiting in the memory queue: the count on the Memory button. */
  proposals?: number;
  /** Channels paused and waiting for the user: the count on the Channels button. */
  pausedChannels?: number;
  onOpenChannels: () => void;
  onOpenMemory: () => void;
  onOpenSettings: () => void;
}

const RING_RADIUS = 6.5;
const RING_LENGTH = 2 * Math.PI * RING_RADIUS;

/** A small ring filled with `pct` percent (none: the empty track). */
function UsageRing({ pct, tone }: { pct: number | null; tone: UsageTone }) {
  const filled = pct === null ? 0 : Math.max(0, Math.min(100, pct));
  return (
    <svg
      className="sbf-ring"
      data-tone={tone}
      viewBox="0 0 16 16"
      aria-hidden="true"
    >
      <circle className="sbf-ring__track" cx="8" cy="8" r={RING_RADIUS} />
      {filled > 0 && (
        <circle
          className="sbf-ring__fill"
          cx="8"
          cy="8"
          r={RING_RADIUS}
          strokeDasharray={RING_LENGTH}
          strokeDashoffset={RING_LENGTH * (1 - filled / 100)}
          transform="rotate(-90 8 8)"
        />
      )}
    </svg>
  );
}

/**
 * Sidebar footer, one row: the usage figure of the open session's connection as a ring and a short
 * text (the figures of every connection are in the tooltip and in Settings), then Memory and Settings.
 */
export default function UsageFooter({
  connections = [],
  activeConnection = null,
  busy = true,
  onOpen,
  proposals = 0,
  pausedChannels = 0,
  onOpenChannels,
  onOpenMemory,
  onOpenSettings,
}: UsageFooterProps) {
  const { t } = useTranslation("globals");
  const blocks = useUsage(connections, busy, activeConnection);
  const row = summaryRow(blocks, activeConnection);
  const figure = row ? summaryOf(blocks, activeConnection) : null;
  const withData = blocks.filter((block) =>
    block.rows.some((item) => item.value !== null)
  );
  return (
    <footer className="sbf" aria-label={t("usageFooter.connectionUsage")}>
      <Tooltip
        align="start"
        content={
          withData.length === 0 ? (
            t("usageFooter.noData")
          ) : (
            <>
              {withData.map((block) => (
                <span
                  key={`${block.id}:${block.connection}`}
                  className="sbf-tip__block"
                >
                  <b>{block.title}</b>
                  {block.rows
                    .filter((item) => item.value !== null)
                    .map((item) => (
                      <span key={item.label} className="mono">
                        {item.label} {item.value}
                        {item.detail ? ` · ${item.detail}` : ""}
                      </span>
                    ))}
                </span>
              ))}
            </>
          )
        }
      >
        <button
          type="button"
          className="sbf-usage"
          onClick={onOpen}
          aria-label={
            figure
              ? t("usageFooter.openUsageFor", { figure })
              : t("usageFooter.openUsage")
          }
        >
          <UsageRing
            pct={row?.meter?.pct ?? null}
            tone={row?.meter?.tone ?? "accent"}
          />
          {row?.text && <span className="sbf-sum mono">{row.text}</span>}
        </button>
      </Tooltip>
      <div className="sbf-actions">
        <Tooltip align="end" content={t("sessions:channelsModal.title")}>
          <IconButton
            onClick={onOpenChannels}
            aria-label={t("sessions:channelsModal.title")}
          >
            <ChatsCircle className="ic" aria-hidden="true" />
            {pausedChannels > 0 && (
              <Badge
                variant="count"
                className="rail-badge"
                aria-label={t("sessions:channelsModal.pausedChannels", {
                  n: pausedChannels,
                })}
              >
                {pausedChannels}
              </Badge>
            )}
          </IconButton>
        </Tooltip>
        <Tooltip align="end" content={t("common:general.memory")}>
          <IconButton
            onClick={onOpenMemory}
            aria-label={t("common:general.memory")}
          >
            <Brain className="ic" aria-hidden="true" />
            {proposals > 0 && (
              <Badge
                variant="count"
                className="rail-badge"
                aria-label={t("shared.proposalsForYourMemory", {
                  n: proposals,
                })}
              >
                {proposals}
              </Badge>
            )}
          </IconButton>
        </Tooltip>
        <Tooltip align="end" content={t("common:general.settings")}>
          <IconButton
            onClick={onOpenSettings}
            aria-label={t("common:general.settings")}
          >
            <Gear className="ic" aria-hidden="true" />
          </IconButton>
        </Tooltip>
      </div>
    </footer>
  );
}
