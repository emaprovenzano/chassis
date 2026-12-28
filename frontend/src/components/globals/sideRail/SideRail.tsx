import "./SideRail.scss";
import type { ReactNode } from "react";
import { SidebarSimple } from "@phosphor-icons/react";
import Badge from "@/components/ui/badge/Badge";
import Tooltip from "@/components/ui/tooltip/Tooltip";
import { useTranslation } from "react-i18next";
import IconButton from "@/components/ui/iconButton/IconButton";

export interface RailItem {
  id: string;
  label: string;
  icon: ReactNode;
  /** The panel shows this item right now. */
  on?: boolean;
  /** Waiting count on the corner of the icon. */
  badge?: number;
  badgeLabel?: string;
  onClick: () => void;
}

interface SideRailProps {
  label: string;
  open: boolean;
  onToggle: () => void;
  toggleLabel: string;
  items: RailItem[];
}

/** The icon column of the collapsed sidebar: a toggle on top, one icon per tab, tooltips with the names. */
export default function SideRail({
  label,
  open,
  onToggle,
  toggleLabel,
  items,
}: SideRailProps) {
  const { t } = useTranslation("globals");
  return (
    <nav className="rail" aria-label={label}>
      <Tooltip content={toggleLabel} side="right">
        <IconButton
          onClick={onToggle}
          aria-label={toggleLabel}
          aria-expanded={open}
        >
          <SidebarSimple className="ic ic--flip" aria-hidden="true" />
        </IconButton>
      </Tooltip>
      {items.map((item) => (
        <Tooltip key={item.id} content={item.label} side="right">
          <IconButton
            on={item.on}
            onClick={item.onClick}
            aria-label={item.label}
            aria-pressed={item.on ?? false}
          >
            {item.icon}
            {item.badge !== undefined && item.badge > 0 && (
              <Badge
                variant="count"
                className="rail-badge"
                aria-label={
                  item.badgeLabel ??
                  t("shared.needAttention", { n: item.badge })
                }
              >
                {item.badge}
              </Badge>
            )}
          </IconButton>
        </Tooltip>
      ))}
    </nav>
  );
}
