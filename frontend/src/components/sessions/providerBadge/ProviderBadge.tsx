import { useConnectionColors } from "@/contexts/ConnectionColorsContext";
import { connectionColor } from "@/utils/ConnectionColorsUtils";
import Badge from "@/components/ui/badge/Badge";
import { useModelName } from "@/hooks/useModelName";
import i18n from "@/libs/lang/i18n";

interface ProviderBadgeProps {
  connection: string | null | undefined;
  /** The connection's harness: its color when the connection has none of its own. */
  harness?: string | null;
  model: string | null | undefined;
}

/** One color per connection, else per harness (configurable in Settings), text is the model name. */
export default function ProviderBadge({
  connection,
  harness,
  model,
}: ProviderBadgeProps) {
  const color = connectionColor(useConnectionColors(), connection, harness);
  const modelNamed = useModelName();
  // Display only: the provider's name for it, else the id without `provider/`; the title keeps the full id.
  const label =
    (model?.trim() ? modelNamed(connection, model.trim()) : "") ||
    connection?.trim() ||
    "model";
  const title =
    [connection, model].filter(Boolean).join(" · ") ||
    i18n.t("sessions:providerBadge.unknownConnection");
  return (
    <Badge variant="model" color={color} title={title}>
      {label}
    </Badge>
  );
}
