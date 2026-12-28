import "./ProvidersList.scss";
import { PencilSimple, Trash } from "@phosphor-icons/react";
import type { ConnectionInfo } from "@/globals/ts/types/ResInterfaces";
import { useTranslation } from "react-i18next";
import Card from "@/components/ui/card/Card";
import IconButton from "@/components/ui/iconButton/IconButton";
import StatusDot from "@/components/ui/statusDot/StatusDot";
import Badge from "@/components/ui/badge/Badge";

interface ProvidersListProps {
  connections: ConnectionInfo[];
  /** Harness id → an update is available for its CLI. */
  harnessUpdates?: Record<string, boolean>;
  onEdit: (connection: ConnectionInfo) => void;
  onRemove: (connection: ConnectionInfo) => void;
}

/** A connection talks to its harness through the user's subscription, or through an API key. */
function usesApiKey(connection: ConnectionInfo): boolean {
  return Boolean(connection.endpoint || connection.secret_source);
}

/**
 * The connections as one row each: the status dot and the name, then "harness · account · state",
 * the active models as chips, and the edit and remove icons. No table: on a phone the same row
 * simply narrows.
 */
export default function ProvidersList({
  connections,
  harnessUpdates = {},
  onEdit,
  onRemove,
}: ProvidersListProps) {
  const { t } = useTranslation("settings");
  return (
    <Card flush>
      <ul className="card-rows card-rows--list">
        {connections.map((connection) => {
          const state = connection.available
            ? t("providersList.ready")
            : (connection.reason ?? t("providersTable.unavailable"));
          const stateLabel = connection.available
            ? t("providersTable.available")
            : (connection.reason ?? t("providersTable.unavailable"));
          return (
            <li className="provider-row" key={connection.id}>
              <div className="provider-row__main">
                <span className="provider-row__name">
                  <StatusDot
                    ok={connection.available}
                    role="img"
                    aria-label={stateLabel}
                    title={stateLabel}
                  />
                  {connection.label}
                  {harnessUpdates[connection.harness] && (
                    <Badge variant="info">
                      {t("providersList.updateBadge")}
                    </Badge>
                  )}
                </span>
                <span
                  className={`provider-row__meta${!connection.available ? " is-warn" : ""}`}
                >
                  {connection.harness_label} ·{" "}
                  {usesApiKey(connection)
                    ? t("providersList.apiKey")
                    : t("providersList.subscription")}{" "}
                  · {state} ·{" "}
                  {t("providersList.models", {
                    count: connection.models.length,
                  })}
                </span>
              </div>
              <span className="provider-row__acts">
                <IconButton
                  aria-label={t("shared.edit", { label: connection.label })}
                  title={t("shared.edit", { label: connection.label })}
                  onClick={() => onEdit(connection)}
                >
                  <PencilSimple className="ic" aria-hidden="true" />
                </IconButton>
                {/* the subscription can be removed too, and added back. */}
                <IconButton
                  aria-label={t("providersTable.remove", {
                    label: connection.label,
                  })}
                  title={t("providersTable.remove", {
                    label: connection.label,
                  })}
                  onClick={() => onRemove(connection)}
                >
                  <Trash className="ic" aria-hidden="true" />
                </IconButton>
              </span>
            </li>
          );
        })}
      </ul>
    </Card>
  );
}
