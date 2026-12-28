import { useEffect, useState } from "react";
import { subscribeLive } from "@/services/LiveFeedService";

/**
 * The update check's version, from the live stream (`events/service.py` "updates").
 *
 * `undefined` until the stream has carried the value once, then the last one seen. The check
 * starts with the server, so a read at load often answers before its first result: whoever waits
 * for this value hears the check that stores an answer later.
 */
export function useUpdatesVersion(): number | undefined {
  const [version, setVersion] = useState<number | undefined>(undefined);
  useEffect(
    () =>
      subscribeLive((payload) => {
        if (payload.updates === undefined) {
          return;
        }
        // The state's bail-out skips an equal value: the first sight counts too.
        setVersion(payload.updates);
      }),
    []
  );
  return version;
}
