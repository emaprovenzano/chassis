import type { ConnectionInfo } from "@/globals/ts/types/ResInterfaces";
import i18n from "@/libs/lang/i18n";

/**
 * Which harness a connection runs, as one short label for the connections table: the harness's
 * name, plus "API key" when the connection points it at another server. The long explanation is
 * the tooltip of the column.
 */
export function harnessLabel(connection: ConnectionInfo): string {
  return connection.endpoint
    ? `${connection.harness_label} · ${i18n.t("settings:shared.apiKey")}`
    : connection.harness_label;
}
