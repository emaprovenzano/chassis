import {
  cancelChannelDraft,
  confirmChannelDraft,
} from "@/services/ChannelsService";
import type {
  ChannelScope,
  ChannelTargetSpec,
} from "@/globals/ts/types/DataInterfaces";

/** The channel card actions: each one calls the API, then asks the sidebar to refresh. */
export function useChannelActions(onChannelsChanged?: () => void) {
  async function confirmDraft(
    draftId: string,
    target: ChannelTargetSpec,
    text: string,
    scope?: ChannelScope
  ): Promise<void> {
    await confirmChannelDraft(draftId, { target, text }, scope);
    onChannelsChanged?.();
  }

  async function cancelDraft(
    draftId: string,
    scope?: ChannelScope
  ): Promise<void> {
    await cancelChannelDraft(draftId, scope);
    onChannelsChanged?.();
  }

  return { confirmDraft, cancelDraft };
}
