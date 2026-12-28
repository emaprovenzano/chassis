import { useCallback, useEffect, useRef, useState } from "react";
import type { ConnectionInfo } from "@/globals/ts/types/ResInterfaces";
import { subscribeLive } from "@/services/LiveFeedService";
import { listConnections } from "@/services/SessionsService";
import i18n from "@/libs/lang/i18n";

export interface ConnectionsController {
  connections: ConnectionInfo[];
  loading: boolean;
  error: string | null;
  /** Read the catalog again: after a connection is added, edited or removed. */
  refresh: () => void;
}

/**
 * The connection catalog. It changes when the user edits it in Settings, so a save asks for a new
 * copy instead of leaving every dropdown (and the connection table) on the old one until a reload.
 */
export function useConnections(): ConnectionsController {
  const [connections, setConnections] = useState<ConnectionInfo[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [tick, setTick] = useState(0);

  const refresh = useCallback(() => {
    setTick((value) => value + 1);
  }, []);

  // The server refreshes the model lists in the background: a new list arrives on the stream.
  const seenModels = useRef<number | undefined>(undefined);
  useEffect(
    () =>
      subscribeLive((payload) => {
        const next = payload.models;
        if (next === undefined) {
          return;
        }
        // The first sight counts too: the list read at load may predate the refresh.
        if ((seenModels.current ?? 0) !== next) {
          refresh();
        }
        seenModels.current = next;
      }),
    [refresh]
  );

  useEffect(() => {
    let active = true;
    listConnections()
      .then((next) => {
        if (active) {
          setConnections(next);
          setError(null);
        }
      })
      .catch((cause) => {
        if (active) {
          setError(
            cause instanceof Error
              ? cause.message
              : i18n.t("common:loadErrors.fProviders")
          );
        }
      })
      .finally(() => {
        if (active) {
          setLoading(false);
        }
      });
    return () => {
      active = false;
    };
  }, [tick]);

  return { connections, loading, error, refresh };
}
