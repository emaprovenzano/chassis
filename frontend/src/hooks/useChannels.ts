import { useCallback, useEffect, useRef, useState } from "react";
import type { Channel } from "@/globals/ts/types/ResInterfaces";
import { listChannels } from "@/services/ChannelsService";
import i18n from "@/libs/lang/i18n";

export interface ChannelsController {
  channels: Channel[];
  projectChannels: Channel[];
  refresh: () => Promise<void>;
  error: string | null;
}

/**
 * The project's channels and the channels with other projects, refreshed whenever the run list is
 * refetched (`refreshKey`) and after a channel action. They are small: no separate live stream is
 * needed. `projectChannels` stays empty in a single-project app (404).
 */
export function useChannels(refreshKey: number): ChannelsController {
  const [channels, setChannels] = useState<Channel[]>([]);
  const [projectChannels, setProjectChannels] = useState<Channel[]>([]);
  const [error, setError] = useState<string | null>(null);
  const generation = useRef(0);
  const alive = useRef(true);

  useEffect(() => {
    alive.current = true;
    return () => {
      alive.current = false;
    };
  }, []);

  const load = useCallback(async () => {
    const current = ++generation.current;
    const own = listChannels().then(
      (next) => {
        if (alive.current && current === generation.current) {
          setChannels(next);
          setError(null);
        }
      },
      (cause) => {
        if (alive.current && current === generation.current) {
          setError(
            cause instanceof Error
              ? cause.message
              : i18n.t("common:loadErrors.fChannels")
          );
        }
      }
    );
    const projects = listChannels(null, "projects").then(
      (next) => {
        if (alive.current && current === generation.current) {
          setProjectChannels(next);
        }
      },
      () => {
        if (alive.current && current === generation.current) {
          setProjectChannels([]);
        }
      }
    );
    await Promise.all([own, projects]);
  }, []);

  useEffect(() => {
    void load();
  }, [refreshKey, load]);

  const refresh = useCallback(async () => {
    await load();
  }, [load]);

  return { channels, projectChannels, refresh, error };
}
