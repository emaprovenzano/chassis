import "./ChannelKicker.scss";
import { useTranslation } from "react-i18next";

/** The small "CHANNEL" label that opens a channel line in the thread and in the run's stream. */
export default function ChannelKicker() {
  const { t } = useTranslation("chat");
  return <span className="channel-kicker">{t("shared.channel")}</span>;
}
