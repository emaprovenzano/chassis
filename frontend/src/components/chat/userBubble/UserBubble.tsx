import type { ReactNode } from "react";
import { useTranslation } from "react-i18next";

interface UserBubbleProps {
  /** The message text (or its parts), as the thread shows it. */
  children: ReactNode;
}

/** The user's message: one bubble for the chat thread, the start page and the event stream. */
export default function UserBubble({ children }: UserBubbleProps) {
  const { t } = useTranslation("chat");
  return (
    <div className="msg-u">
      <div className="who">{t("userBubble.you")}</div>
      {children}
    </div>
  );
}
