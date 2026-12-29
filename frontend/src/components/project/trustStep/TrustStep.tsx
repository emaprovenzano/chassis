import "./TrustStep.scss";
import { Check } from "@phosphor-icons/react";
import type { TrustItem } from "@/globals/ts/types/ResInterfaces";
import { useTranslation } from "react-i18next";
import Button from "@/components/ui/button/Button";
import Hint from "@/components/ui/hint/Hint";
import TrustItems from "./TrustItems";

interface TrustStepProps {
  items: TrustItem[];
  onChoose: (trusted: boolean) => void;
  /** The choice made so far, when the step shows it; `undefined` keeps the plain pair. */
  value?: boolean | null;
}

/** What trusting this folder covers, and the two choices. Shared by both wizards. */
export default function TrustStep({ items, onChoose, value }: TrustStepProps) {
  const { t } = useTranslation("project");
  const chosen = value !== undefined;
  const trusted = value === true;
  const restricted = value === false;
  return (
    <section className="add-step trust-step">
      <h3 className="add-step__title">{t("addProjectModal.trust.title")}</h3>
      <Hint>{t("addProjectModal.trust.paragraph")}</Hint>
      <Hint>{t("addProjectModal.trust.workers")}</Hint>
      <TrustItems items={items} />
      <div className="trust-step__actions">
        <Button
          variant={!chosen || trusted ? "primary" : "secondary"}
          aria-pressed={chosen ? trusted : undefined}
          onClick={() => onChoose(true)}
        >
          {trusted && <Check className="ic" aria-hidden="true" />}
          {t("addProjectModal.trust.trust")}
        </Button>
        <Button
          variant={restricted ? "primary" : "secondary"}
          aria-pressed={chosen ? restricted : undefined}
          onClick={() => onChoose(false)}
        >
          {restricted && <Check className="ic" aria-hidden="true" />}
          {t("addProjectModal.trust.restricted")}
        </Button>
      </div>
      {chosen && (
        <Hint role="status" className="trust-step__status">
          {trusted
            ? t("addProjectModal.trust.chosenTrusted")
            : restricted
              ? t("addProjectModal.trust.chosenRestricted")
              : ""}
        </Hint>
      )}
    </section>
  );
}
