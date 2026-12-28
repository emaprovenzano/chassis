import { useTranslation } from "react-i18next";
import Button from "@/components/ui/button/Button";

interface PagerProps {
  current: number;
  pages: number;
  onPage: (page: number) => void;
}

/** Previous / next with "Page N of M": under every paginated list of the Recap. */
export default function Pager({ current, pages, onPage }: PagerProps) {
  const { t } = useTranslation("sessions");
  if (pages <= 1) {
    return null;
  }
  return (
    <nav className="recap-pager" aria-label={t("recapView.pages")}>
      <Button
        size="tool"
        disabled={current === 0}
        onClick={() => onPage(current - 1)}
      >
        {t("recapView.previousPage")}
      </Button>
      <span className="mono">
        {t("recapView.pageOf", { page: current + 1, pages })}
      </span>
      <Button
        size="tool"
        disabled={current >= pages - 1}
        onClick={() => onPage(current + 1)}
      >
        {t("recapView.nextPage")}
      </Button>
    </nav>
  );
}
