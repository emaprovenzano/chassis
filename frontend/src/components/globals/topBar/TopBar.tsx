import "./TopBar.scss";
import type { ReactNode } from "react";
import { Brain, Gear, MagnifyingGlass } from "@phosphor-icons/react";
import { useTranslation } from "react-i18next";
import { STATUS_LABELS, type BackendStatus } from "@/utils/enums/BackendStatus";
import Badge from "@/components/ui/badge/Badge";
import BrandMark from "@/components/ui/brandMark/BrandMark";
import IconButton from "@/components/ui/iconButton/IconButton";

export type { BackendStatus };

interface TopBarProps {
  projectName: string;
  status: BackendStatus;
  onOpenSearch: () => void;
  settingsOpen?: boolean;
  onToggleSettings?: () => void;
  /** Agent proposals for the user's memory waiting for a Confirm. */
  proposals?: number;
  onOpenProposals?: () => void;
  /** Wraps the brand so it opens the project switcher. */
  wrapBrand?: (brand: ReactNode) => ReactNode;
}

export default function TopBar({
  projectName,
  status,
  onOpenSearch,
  settingsOpen = false,
  onToggleSettings,
  wrapBrand,
  proposals = 0,
  onOpenProposals,
}: TopBarProps) {
  const { t } = useTranslation("globals");
  const brand = (
    <>
      <BrandMark />
      <span className="brand">chassis</span>
    </>
  );
  return (
    <header className="top">
      <div className="proj" title={t(STATUS_LABELS[status])}>
        {wrapBrand ? wrapBrand(brand) : brand}
        <span className="sep">/</span>
        <span className="pn">{projectName}</span>
      </div>
      <button
        type="button"
        className="search"
        onClick={onOpenSearch}
        title={t("topBar.searchRunsCtrlK")}
      >
        <MagnifyingGlass className="ic" aria-hidden="true" />
        <span>{t("common:general.searchFilesMemoryChats")}</span>
        <kbd>Ctrl K</kbd>
      </button>
      {proposals > 0 && onOpenProposals && (
        <IconButton
          className="top-proposals"
          onClick={onOpenProposals}
          title={t("shared.proposalsForYourMemory", { n: proposals })}
          aria-label={t("shared.proposalsForYourMemory", { n: proposals })}
        >
          <Brain className="ic" aria-hidden="true" />
          <Badge variant="count">{proposals}</Badge>
        </IconButton>
      )}
      {onToggleSettings && (
        <IconButton
          className="top-settings"
          on={settingsOpen}
          onClick={onToggleSettings}
          title={t("common:general.settings")}
          aria-label={t("common:general.settings")}
          aria-pressed={settingsOpen}
        >
          <Gear className="ic" aria-hidden="true" />
        </IconButton>
      )}
    </header>
  );
}
