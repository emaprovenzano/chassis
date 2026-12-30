import "./AttachButton.scss";
import { Paperclip } from "@phosphor-icons/react";
import { useTranslation } from "react-i18next";
import Button from "@/components/ui/button/Button";

interface AttachButtonProps {
  onClick?: () => void;
}

/** "Attach" inside a composer box: opens the hidden file input. */
export default function AttachButton({ onClick }: AttachButtonProps) {
  const { t } = useTranslation("chat");
  return (
    <Button
      variant="ghost"
      size="sm"
      className="comp-attach"
      onClick={onClick}
      aria-label={t("attachButton.attachFiles")}
      title={t("attachButton.attachFiles")}
    >
      <Paperclip className="ic" aria-hidden="true" />
      {t("attachButton.attach")}
    </Button>
  );
}
