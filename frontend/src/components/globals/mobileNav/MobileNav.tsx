import "./MobileNav.scss";
import { ChatCircleText, List, type Icon } from "@phosphor-icons/react";
import { useTranslation } from "react-i18next";
import Badge from "@/components/ui/badge/Badge";

export type Pane = "list" | "main";

interface MobileNavProps {
  pane: Pane;
  onPane: (pane: Pane) => void;
  /** Sessions that need the user, shown on the Browse item. */
  badge: number;
}

const ITEMS: ReadonlyArray<{ id: Pane; label: string; Icon: Icon }> = [
  { id: "list", label: "globals:mobileNav.browse", Icon: List },
  { id: "main", label: "globals:mobileNav.main", Icon: ChatCircleText },
];

/**
 * Phone layout: the center is the base, Browse (sessions, files) slides over it. The two items never
 * change; tapping an open drawer's item closes it. The side panel and the diff are sheets of their own.
 */
export default function MobileNav({ pane, onPane, badge }: MobileNavProps) {
  const { t } = useTranslation("globals");
  return (
    <nav className="mnav" aria-label={t("mobileNav.panes")}>
      {ITEMS.map(({ id, label, Icon }) => (
        <button
          key={id}
          type="button"
          className={pane === id ? "on" : ""}
          aria-current={pane === id ? "page" : undefined}
          onClick={() => onPane(pane === id && id !== "main" ? "main" : id)}
        >
          <Icon className="ic" aria-hidden="true" />
          {t(label)}
          {id === "list" && badge > 0 && (
            <Badge
              variant="count"
              aria-label={t("shared.needAttention", { n: badge })}
            >
              {badge}
            </Badge>
          )}
        </button>
      ))}
    </nav>
  );
}
