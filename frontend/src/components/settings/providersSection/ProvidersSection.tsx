import { useEffect, useRef, useState } from "react";
import { Plus } from "@phosphor-icons/react";
import "./ProvidersSection.scss";
import { getSettings } from "@/services/SettingsService";
import {
  fetchHarnessUpdates,
  removeConnection,
} from "@/services/SessionsService";
import { useUpdatesVersion } from "@/hooks/useUpdatesVersion";
import type {
  ConnectionInfo,
  HarnessUpdate,
  Settings,
} from "@/globals/ts/types/ResInterfaces";
import { useTranslation } from "react-i18next";
import { DEFAULT_CONNECTION_COLORS } from "@/contexts/ConnectionColorsContext";
import Button from "@/components/ui/button/Button";
import ConfirmDialog from "@/components/ui/confirmDialog/ConfirmDialog";
import EmptyState from "@/components/ui/emptyState/EmptyState";
import AddProviderModal from "@/components/settings/addProviderModal/AddProviderModal";
import ProviderModal from "@/components/settings/providerModal/ProviderModal";
import ProvidersList from "@/components/settings/providersList/ProvidersList";
import SettingsSectionFrame from "@/components/settings/settingsSectionFrame/SettingsSectionFrame";
import StatusText from "@/components/ui/statusText/StatusText";

interface ProvidersSectionProps {
  connections: ConnectionInfo[];
  settings: Settings | null;
  /** A connection to open in its modal at once (the update toast). */
  focusConnection?: string | null;
  onSaved: (next: Settings) => void;
  /** A connection was added, edited or removed: refresh the list the shell holds. */
  onConnectionsChanged?: () => void;
}

/** The connections: the table, and the add, edit and remove dialogs. */
export default function ProvidersSection({
  connections,
  settings,
  focusConnection = null,
  onSaved,
  onConnectionsChanged,
}: ProvidersSectionProps) {
  const { t } = useTranslation("settings");
  const [adding, setAdding] = useState(false);
  const [editing, setEditing] = useState<ConnectionInfo | null>(null);
  const [removing, setRemoving] = useState<ConnectionInfo | null>(null);
  const [connectionError, setConnectionError] = useState<string | null>(null);
  /** Harness id → its last update check: badges and the edit modal's banner. */
  const [updates, setUpdates] = useState<Record<string, HarnessUpdate>>({});
  const colors =
    settings?.appearance?.connection_colors ?? DEFAULT_CONNECTION_COLORS;
  /** The connection the update toast asked to open, kept until its update rows are read. */
  const pendingFocus = useRef(focusConnection);

  // The check starts with the server: its first answer arrives after this section may have read
  // an empty list, so a new answer (a new updates version) is read again.
  const updatesVersion = useUpdatesVersion();
  useEffect(() => {
    let active = true;
    /** The toast's connection opens only after this read, so its banner is in the same commit. */
    function openFocused() {
      const id = pendingFocus.current;
      if (!id) {
        return;
      }
      pendingFocus.current = null;
      setEditing(connections.find((item) => item.id === id) ?? null);
    }
    fetchHarnessUpdates().then(
      (rows) => {
        if (!active) {
          return;
        }
        setUpdates(Object.fromEntries(rows.map((row) => [row.harness, row])));
        openFocused();
      },
      () => {
        if (!active) {
          return;
        }
        setUpdates({});
        openFocused();
      }
    );
    return () => {
      active = false;
    };
    // The focus opens with the first read; `connections` is current when that read answers.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [updatesVersion]);

  async function remove(id: string) {
    setRemoving(null);
    setConnectionError(null);
    try {
      await removeConnection(id);
      onConnectionsChanged?.();
    } catch (cause) {
      setConnectionError(
        cause instanceof Error
          ? cause.message
          : t("providersSection.couldNotRemove")
      );
    }
  }

  return (
    <SettingsSectionFrame>
      <div className="providers-top">
        <span className="providers-top__count">
          {t("providersSection.count", {
            count: connections.length,
            ready: connections.filter((item) => item.available).length,
          })}
        </span>
        <Button variant="primary" onClick={() => setAdding(true)}>
          <Plus className="ic" aria-hidden="true" />
          {t("providersSection.addProvider")}
        </Button>
      </div>
      {connectionError && (
        <StatusText variant="form-error" role="alert">
          {connectionError}
        </StatusText>
      )}
      {connections.length === 0 && (
        <EmptyState>
          {t("providersSection.noConnectionConfiguredYet")}
        </EmptyState>
      )}
      <ProvidersList
        connections={connections}
        harnessUpdates={Object.fromEntries(
          Object.entries(updates).map(([harness, row]) => [
            harness,
            row.available,
          ])
        )}
        onEdit={setEditing}
        onRemove={setRemoving}
      />
      <p className="card__note">{t("providersSection.footnote")}</p>
      {removing && (
        <ConfirmDialog
          title={t("providersSection.remove", { label: removing.label })}
          body={
            removing.secret_source === "keyring"
              ? t("providersSection.itsModelsAndSettings")
              : t("providersSection.itsModelsAndSettingsAre")
          }
          confirmLabel={t("common:general.remove")}
          danger
          onCancel={() => setRemoving(null)}
          onConfirm={() => void remove(removing.id)}
        />
      )}
      {adding && (
        <AddProviderModal
          onCancel={() => setAdding(false)}
          onSaved={() => {
            setAdding(false);
            onConnectionsChanged?.();
          }}
        />
      )}
      {editing && (
        <ProviderModal
          key={editing.id}
          connection={
            connections.find((item) => item.id === editing.id) ?? editing
          }
          color={
            colors[editing.id] ??
            DEFAULT_CONNECTION_COLORS[editing.id] ??
            DEFAULT_CONNECTION_COLORS[editing.harness] ??
            "#8f94ab"
          }
          update={updates[editing.harness] ?? null}
          onCancel={() => setEditing(null)}
          onRefreshed={onConnectionsChanged}
          onSaved={() => {
            setEditing(null);
            // Re-read the colours and the catalog: the table and every dropdown follow at once.
            getSettings().then(onSaved, () => undefined);
            onConnectionsChanged?.();
          }}
        />
      )}
    </SettingsSectionFrame>
  );
}
