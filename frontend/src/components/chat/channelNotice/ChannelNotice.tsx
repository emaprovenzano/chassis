import "./ChannelNotice.scss";
import { useTranslation } from "react-i18next";
import type { ChannelEvent } from "@/globals/ts/types/DataInterfaces";
import ChannelKicker from "@/components/chat/channelKicker/ChannelKicker";
import { clockTime } from "@/utils/DayGroupUtils";
import { channelTitle, eventSides } from "@/utils/ChannelLabelUtils";

interface ChannelNoticeProps {
  item: ChannelEvent;
}

/** A system notice in a channel: one line, never a card and never a button. */
export default function ChannelNotice({ item }: ChannelNoticeProps) {
  const { t } = useTranslation("chat");
  const { opener, other } = eventSides(item);
  const title = channelTitle(opener, other, t);
  return (
    <div className="chan-notice" role="status" title={title}>
      <ChannelKicker />
      <span className="chan-notice__text">{item.text}</span>
      {item.status === "pending" && (
        <span className="chan-st is-pending">{t("channelCard.pending")}</span>
      )}
      {item.created_at && (
        <span className="chan-notice__time">{clockTime(item.created_at)}</span>
      )}
    </div>
  );
}
