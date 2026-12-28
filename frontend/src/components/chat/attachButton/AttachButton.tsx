import "./AttachButton.scss";
import { Paperclip } from "@phosphor-icons/react";
import { useTranslation } from "react-i18next";
import Button from "@/components/ui/button/Button";

/** "Attach" inside a composer box. Not wired yet: the same disabled button in every composer. */
export default function AttachButton() {
  const { t } = useTranslation("chat");
  return (
    <Button
      variant="ghost"
      size="sm"
      className="comp-attach"
      disabled
      aria-label={t("attachButton.attachFilesComingSoon")}
      title={t("attachButton.attachFilesComingSoon")}
    >
      <Paperclip className="ic" aria-hidden="true" />
      {t("attachButton.attach")}
    </Button>
  );
}
