import type {
  ChannelScope,
  ChannelTarget,
  ChannelTargetSpec,
} from "@/globals/ts/types/DataInterfaces";
import type {
  Channel,
  ChannelDraftConfirmed,
  ChannelMessage,
  MessageState,
} from "@/globals/ts/types/ResInterfaces";
import { apiDelete, apiGet, apiPost } from "./config/apiClient";

/** One query string for session and scope, so the two can travel together. */
function channelQuery(
  params: { session?: string | null; scope?: ChannelScope } = {}
): string {
  const search = new URLSearchParams();
  if (params.session) {
    search.set("session", params.session);
  }
  if (params.scope === "projects") {
    search.set("scope", "projects");
  }
  const query = search.toString();
  return query ? `?${query}` : "";
}

export function listChannels(
  sessionId?: string | null,
  scope?: ChannelScope
): Promise<Channel[]> {
  return apiGet<Channel[]>(
    `/api/channels${channelQuery({ session: sessionId, scope })}`
  );
}

export function listChannelMessages(
  id: string,
  scope?: ChannelScope
): Promise<ChannelMessage[]> {
  return apiGet<ChannelMessage[]>(
    `/api/channels/${encodeURIComponent(id)}/messages${channelQuery({ scope })}`
  );
}

export function listChannelTargets(
  sessionId?: string | null
): Promise<ChannelTarget[]> {
  return apiGet<ChannelTarget[]>(
    `/api/channels/targets${channelQuery({ session: sessionId })}`
  );
}

/** Send: open the channel (creating the target session when new) and queue the message. */
export function confirmChannelDraft(
  draftId: string,
  body: { target?: ChannelTargetSpec; text?: string } = {},
  scope?: ChannelScope
): Promise<ChannelDraftConfirmed> {
  return apiPost(
    `/api/channels/drafts/${encodeURIComponent(draftId)}/confirm${channelQuery({ scope })}`,
    body
  );
}

/** Cancel: drop the draft, create nothing. */
export function cancelChannelDraft(
  draftId: string,
  scope?: ChannelScope
): Promise<MessageState> {
  return apiDelete(
    `/api/channels/drafts/${encodeURIComponent(draftId)}${channelQuery({ scope })}`
  );
}

export function pauseChannel(
  id: string,
  scope?: ChannelScope
): Promise<Channel> {
  return apiPost<Channel>(
    `/api/channels/${encodeURIComponent(id)}/pause${channelQuery({ scope })}`
  );
}

export function resumeChannel(
  id: string,
  scope?: ChannelScope
): Promise<Channel> {
  return apiPost<Channel>(
    `/api/channels/${encodeURIComponent(id)}/resume${channelQuery({ scope })}`
  );
}

export function closeChannel(
  id: string,
  reason?: string,
  scope?: ChannelScope
): Promise<Channel> {
  return apiPost<Channel>(
    `/api/channels/${encodeURIComponent(id)}/close${channelQuery({ scope })}`,
    {
      reason: reason ?? null,
    }
  );
}

export function sendMessageNow(
  messageId: number,
  scope?: ChannelScope
): Promise<MessageState> {
  return apiPost(
    `/api/channels/messages/${messageId}/send-now${channelQuery({ scope })}`
  );
}

export function editChannelMessage(
  messageId: number,
  text: string,
  scope?: ChannelScope
): Promise<MessageState> {
  return apiPost(
    `/api/channels/messages/${messageId}/edit${channelQuery({ scope })}`,
    { text }
  );
}

export function dropChannelMessage(
  messageId: number,
  scope?: ChannelScope
): Promise<MessageState> {
  return apiPost(
    `/api/channels/messages/${messageId}/drop${channelQuery({ scope })}`
  );
}

/** The stored output of one gate command (plain text). */
export function fetchGateOutput(outputUrl: string): Promise<string> {
  return apiGet<string>(outputUrl);
}
