import "./TrustStep.scss";
import type { TrustItem } from "@/globals/ts/types/ResInterfaces";
import { useTranslation } from "react-i18next";
import Button from "@/components/ui/button/Button";
import Hint from "@/components/ui/hint/Hint";
import TrustItems from "./TrustItems";

interface TrustStepProps {
  items: TrustItem[];
  onChoose: (trusted: boolean) => void;
}

/** What trusting this folder covers, and the two choices. Shared by both wizards. */
export default function TrustStep({ items, onChoose }: TrustStepProps) {
  const { t } = useTranslation("project");
  return (
    <section className="add-step trust-step">
      <h3 className="add-step__title">{t("addProjectModal.trust.title")}</h3>
      <Hint>{t("addProjectModal.trust.paragraph")}</Hint>
      <Hint>{t("addProjectModal.trust.workers")}</Hint>
      <TrustItems items={items} />
      <div className="trust-step__actions">
        <Button variant="primary" onClick={() => onChoose(true)}>
          {t("addProjectModal.trust.trust")}
        </Button>
        <Button onClick={() => onChoose(false)}>
          {t("addProjectModal.trust.restricted")}
        </Button>
      </div>
    </section>
  );
}
