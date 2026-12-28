import { useEffect, useRef } from "react";
import { useAppSelector } from "@/redux/config/CustomHooks";
import { acquireServerWatch } from "@/services/HealthService";

const noop = () => undefined;

/**
 * Whether the server answers (`HealthService` watches it, once per document). While offline the
 * UI blocks input; when the server comes back `onReconnect` runs and the page stays.
 */
export function useServerWatch(onReconnect: () => void = noop): {
  offline: boolean;
  unauthorized: boolean;
  online: boolean;
} {
  const { down, online, unauthorized } = useAppSelector(
    (state) => state.server
  );
  const reconnectRef = useRef(onReconnect);
  useEffect(() => {
    reconnectRef.current = onReconnect;
  }, [onReconnect]);

  useEffect(() => acquireServerWatch(() => reconnectRef.current()), []);

  return { offline: down, unauthorized, online };
}
