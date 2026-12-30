import "./ChannelsModal.scss";
import "@/components/settings/settingsView/SettingsView.scss";
import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { useTranslation } from "react-i18next";
import type {
  ChannelScope,
  SessionKind,
} from "@/globals/ts/types/DataInterfaces";
import type {
  Channel,
  ChannelMessage,
  RunSummary,
} from "@/globals/ts/types/ResInterfaces";
import {
  closeChannel,
  dropChannelMessage,
  editChannelMessage,
  listChannelMessages,
  pauseChannel,
  resumeChannel,
  sendMessageNow,
} from "@/services/ChannelsService";
import { errorText } from "@/services/ApiErrorService";
import { isPageActive } from "@/hooks/usePageActive";
import { currentProjectId } from "@/services/RouteService";
import { clockTime } from "@/utils/DayGroupUtils";
import Markdown from "@/components/chat/markdown/Markdown";
import Badge, { type BadgeVariant } from "@/components/ui/badge/Badge";
import Button from "@/components/ui/button/Button";
import ConfirmDialog from "@/components/ui/confirmDialog/ConfirmDialog";
import EmptyState from "@/components/ui/emptyState/EmptyState";
import Modal from "@/components/ui/modal/Modal";
import ModalHeader from "@/components/ui/modalHeader/ModalHeader";
import RowHint from "@/components/ui/rowHint/RowHint";
import SectionLabel from "@/components/ui/sectionLabel/SectionLabel";
import Skeleton from "@/components/ui/skeleton/Skeleton";
import StatusText from "@/components/ui/statusText/StatusText";
import {
  channelTitle,
  memberLine,
  roleLabel,
  type ChannelSide,
  type Translate,
} from "@/utils/ChannelLabelUtils";
import ChannelNotice from "@/components/chat/channelNotice/ChannelNotice";

const REFRESH_MS = 5_000;
const STATUS_ORDER: Record<Channel["status"], number> = {
  paused: 0,
  open: 1,
  closed: 2,
};

type ChannelMemberInfo = Channel["members"][number];

interface ScopedChannel {
  channel: Channel;
  /** Absent for this project's channels; "projects" for those with other projects. */
  scope?: ChannelScope;
}

interface ChannelsModalProps {
  /** Channels of this project, from the current project store. */
  channels: Channel[];
  /** Channels between leads of different projects, from the projects store. */
  projectChannels: Channel[];
  runs: RunSummary[];
  onRefreshChannels: () => void | Promise<void>;
  onOpenRun: (runId: string) => void;
  onClose: () => void;
}

function sortChannels(channels: Channel[]): Channel[] {
  return [...channels].sort((first, second) => {
    const status = STATUS_ORDER[first.status] - STATUS_ORDER[second.status];
    if (status !== 0) {
      return status;
    }
    const firstTime =
      Date.parse(first.last_message_at ?? first.updated_at) || 0;
    const secondTime =
      Date.parse(second.last_message_at ?? second.updated_at) || 0;
    return secondTime - firstTime;
  });
}

function orderedMembers(channel: Channel): ChannelMemberInfo[] {
  const opener = channel.members.find(
    (member) => member.id === channel.opened_by
  );
  if (!opener) {
    return channel.members;
  }
  return [
    opener,
    ...channel.members.filter((member) => member.id !== opener.id),
  ];
}

function pairLabel(entry: ScopedChannel, t: Translate): string {
  const [opener, other] = orderedMembers(entry.channel);
  return channelTitle(opener, other, t);
}

function statusVariant(status: Channel["status"]): BadgeVariant {
  if (status === "paused") {
    return "attention";
  }
  return status === "open" ? "success" : "neutral";
}

/** A member opens its session only when it is one of this project's runs. */
function opensRun(
  member: ChannelMemberInfo,
  scope: ChannelScope | undefined,
  runs: RunSummary[],
  currentProject: string | null
): boolean {
  if (!runs.some((run) => run.run_id === member.id)) {
    return false;
  }
  if (
    scope === "projects" &&
    member.project &&
    currentProject &&
    member.project !== currentProject
  ) {
    return false;
  }
  return true;
}

/**
 * Every conversation between sessions: this project's channels and those with other projects,
 * read-only, with Pause / Resume / Close. A paused channel can be resumed from here.
 */
export default function ChannelsModal({
  channels,
  projectChannels,
  runs,
  onRefreshChannels,
  onOpenRun,
  onClose,
}: ChannelsModalProps) {
  const { t } = useTranslation("sessions");
  const currentProject = currentProjectId();
  const thisProject = useMemo<ScopedChannel[]>(
    () => sortChannels(channels).map((channel) => ({ channel })),
    [channels]
  );
  const otherProjects = useMemo<ScopedChannel[]>(
    () =>
      sortChannels(projectChannels).map((channel) => ({
        channel,
        scope: "projects" as const,
      })),
    [projectChannels]
  );
  const entries = useMemo(
    () => [...thisProject, ...otherProjects],
    [thisProject, otherProjects]
  );
  const entryById = useMemo(
    () => new Map(entries.map((entry) => [entry.channel.id, entry])),
    [entries]
  );
  const firstId = entries[0]?.channel.id ?? null;
  const [selectedId, setSelectedId] = useState<string | null>(firstId);
  // Keep the selected channel by id across refreshes; if it disappears, the first one.
  const activeId =
    selectedId && entryById.has(selectedId) ? selectedId : firstId;
  const [detail, setDetail] = useState(false);
  const [messages, setMessages] = useState<ChannelMessage[]>([]);
  const [messagesLoading, setMessagesLoading] = useState(false);
  const [messagesError, setMessagesError] = useState<string | null>(null);
  const [editingId, setEditingId] = useState<number | null>(null);
  const [editText, setEditText] = useState("");
  const [acting, setActing] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);
  const [confirmClose, setConfirmClose] = useState(false);
  const selectedEntry = activeId ? (entryById.get(activeId) ?? null) : null;
  const selectedChannel = selectedEntry?.channel ?? null;
  const selectedIdRef = useRef(activeId);
  const entryByIdRef = useRef(entryById);
  const messagesSeq = useRef(0);
  const messagesRef = useRef<HTMLDivElement>(null);
  const atEndRef = useRef(true);
  const scrollToEndRef = useRef(true);

  useEffect(() => {
    selectedIdRef.current = activeId;
  }, [activeId]);

  useEffect(() => {
    entryByIdRef.current = entryById;
  }, [entryById]);

  const loadMessages = useCallback(
    async (
      channelId: string,
      scope: ChannelScope | undefined,
      initial: boolean
    ) => {
      const requestId = ++messagesSeq.current;
      if (initial) {
        setMessages([]);
        setMessagesError(null);
        setActionError(null);
        setConfirmClose(false);
        setMessagesLoading(true);
        setEditingId(null);
        atEndRef.current = true;
        scrollToEndRef.current = true;
      }
      try {
        const next = await listChannelMessages(channelId, scope);
        if (
          requestId !== messagesSeq.current ||
          selectedIdRef.current !== channelId
        ) {
          return;
        }
        setMessages(next);
        setMessagesError(null);
        if (initial) {
          setMessagesLoading(false);
          scrollToEndRef.current = true;
        }
      } catch (cause) {
        if (
          requestId !== messagesSeq.current ||
          selectedIdRef.current !== channelId
        ) {
          return;
        }
        setMessagesError(
          cause instanceof Error
            ? cause.message
            : t("channelsModal.messagesFailed")
        );
        if (initial) {
          setMessagesLoading(false);
        }
      }
    },
    [
      t,
      setMessages,
      setMessagesError,
      setActionError,
      setConfirmClose,
      setMessagesLoading,
    ]
  );

  // A new selection starts from its first messages: skeleton, at the end.
  useEffect(() => {
    if (!activeId) {
      messagesSeq.current += 1;
      return;
    }
    const entry = entryByIdRef.current.get(activeId);
    if (!entry) {
      messagesSeq.current += 1;
      return;
    }
    void loadMessages(activeId, entry.scope, true);
  }, [activeId, loadMessages]);

  const refreshMessages = useCallback(async () => {
    const channelId = selectedIdRef.current;
    if (!channelId) {
      return;
    }
    const entry = entryByIdRef.current.get(channelId);
    if (!entry) {
      return;
    }
    await loadMessages(channelId, entry.scope, false);
  }, [loadMessages]);

  const refreshChannels = useCallback(async () => {
    try {
      await onRefreshChannels();
    } catch {
      // The hook keeps its own error; this window still shows its messages.
    }
  }, [onRefreshChannels]);

  // Open window: channels and the selected conversation every 5 seconds while the page is active.
  useEffect(() => {
    const timer = window.setInterval(() => {
      if (!isPageActive()) {
        return;
      }
      void refreshChannels();
      void refreshMessages();
    }, REFRESH_MS);
    return () => window.clearInterval(timer);
  }, [refreshChannels, refreshMessages]);

  // Scroll to the end when a channel opens; on refresh only when the user was already there.
  useEffect(() => {
    if (messagesLoading || messagesError || messages.length === 0) {
      return;
    }
    const element = messagesRef.current;
    if (!element) {
      return;
    }
    if (scrollToEndRef.current || atEndRef.current) {
      element.scrollTop = element.scrollHeight;
    }
    scrollToEndRef.current = false;
  }, [messages, messagesLoading, messagesError, activeId]);

  function handleMessagesScroll() {
    const element = messagesRef.current;
    if (!element) {
      return;
    }
    atEndRef.current =
      element.scrollHeight - element.scrollTop - element.clientHeight <= 4;
  }

  async function runAction(action: () => Promise<unknown>, after?: () => void) {
    setActing(true);
    setActionError(null);
    try {
      await action();
      after?.();
      await refreshChannels();
      await refreshMessages();
    } catch (cause) {
      setActionError(
        errorText(cause, t("common:general.theChannelActionFailed"))
      );
    } finally {
      setActing(false);
    }
  }

  function pauseSelected() {
    if (!selectedEntry) {
      return;
    }
    const { channel, scope } = selectedEntry;
    void runAction(() => pauseChannel(channel.id, scope));
  }

  function resumeSelected() {
    if (!selectedEntry) {
      return;
    }
    const { channel, scope } = selectedEntry;
    void runAction(() => resumeChannel(channel.id, scope));
  }

  function closeSelected() {
    const entry = selectedEntry;
    setConfirmClose(false);
    if (!entry) {
      return;
    }
    const { channel, scope } = entry;
    void runAction(() => closeChannel(channel.id, undefined, scope));
  }

  function selectChannel(id: string) {
    setSelectedId(id);
    setDetail(true);
  }

  function openMember(member: ChannelMemberInfo) {
    onOpenRun(member.id);
    onClose();
  }

  function renderGroup(label: string, group: ScopedChannel[]) {
    if (group.length === 0) {
      return null;
    }
    return (
      <div className="channels-nav__group">
        <SectionLabel inList>{label}</SectionLabel>
        {group.map((entry) => {
          const { channel, scope } = entry;
          const labelText = pairLabel(entry, t);
          return (
            <button
              key={`${scope ?? "project"}:${channel.id}`}
              type="button"
              className="settings-nav__item chan-nav__item"
              aria-current={activeId === channel.id ? "page" : undefined}
              title={labelText}
              onClick={() => selectChannel(channel.id)}
            >
              <span className="chan-nav__line1" title={labelText}>
                {labelText}
              </span>
              <span className="chan-nav__meta">
                <Badge variant={statusVariant(channel.status)}>
                  {t(`channelsModal.${channel.status}`)}
                </Badge>
                {channel.pending > 0 && (
                  <RowHint>
                    {t("common:general.pending", { n: channel.pending })}
                  </RowHint>
                )}
              </span>
            </button>
          );
        })}
      </div>
    );
  }

  function kindOf(kind: string | null | undefined): SessionKind | null {
    return kind === "reasoning" || kind === "worker" ? kind : null;
  }

  function sideOf(member: ChannelMemberInfo): ChannelSide {
    return {
      id: member.id,
      title: member.title,
      kind: member.kind,
      project_name: member.project_name,
    };
  }

  function runOf(member: ChannelMemberInfo): RunSummary | undefined {
    if (
      !selectedEntry ||
      !opensRun(member, selectedEntry.scope, runs, currentProject)
    ) {
      return undefined;
    }
    return runs.find((run) => run.run_id === member.id);
  }

  function startEdit(message: ChannelMessage) {
    setActionError(null);
    setEditingId(message.id);
    setEditText(message.text);
  }

  function saveEdit(message: ChannelMessage) {
    if (!selectedEntry) {
      return;
    }
    const scope = selectedEntry.scope;
    void runAction(
      () => editChannelMessage(message.id, editText.trim(), scope),
      () => setEditingId(null)
    );
  }

  function renderMessage(message: ChannelMessage): ReactNode {
    const time = clockTime(message.created_at);
    if (message.kind === "system") {
      const senderMember = selectedChannel?.members.find(
        (member) => member.id === message.from
      );
      const otherMember = selectedChannel?.members.find(
        (member) => member.id !== message.from
      );
      return (
        <div key={message.id} className="channels-msg--system">
          <ChannelNotice
            item={{
              kind: "system",
              message_id: message.id,
              channel_id: selectedChannel?.id ?? null,
              from: message.from,
              from_title: message.from_title,
              from_kind: kindOf(senderMember?.kind),
              to: otherMember?.id ?? null,
              to_title: otherMember?.title,
              to_kind: kindOf(otherMember?.kind),
              text: message.text,
              status: message.status,
              created_at: message.created_at,
            }}
          />
        </div>
      );
    }
    const status =
      message.status === "delivered"
        ? null
        : message.status === "pending"
          ? t("chat:channelCard.pending")
          : message.status === "dropped"
            ? t("chat:channelCard.dropped")
            : message.status;
    if (message.kind === "gate") {
      return (
        <div key={message.id} className="channels-msg channels-msg--aside">
          <span className="channels-msg__from">{message.from_title}</span>
          <span className="channels-msg__time">{time}</span>
          <span className="channels-msg__text">{message.text}</span>
        </div>
      );
    }
    const senderMember = selectedChannel?.members.find(
      (member) => member.id === message.from
    );
    const sender: ChannelSide = senderMember
      ? sideOf(senderMember)
      : { id: message.from, title: message.from_title, kind: null };
    const editing = editingId === message.id;
    const fromOpener = message.from === selectedChannel?.opened_by;
    const scope = selectedEntry?.scope;
    return (
      <div
        key={message.id}
        className={`channels-msg ${fromOpener ? "is-opener" : "is-other"}`}
      >
        <div className="channels-msg__head">
          <span className="channels-msg__from">
            {`${roleLabel(sender.kind, t, sender.project_name)}: ${message.from_title}`}
          </span>
          <span className="channels-msg__time">{time}</span>
          {status && (
            <span className={`chan-st is-${message.status}`}>{status}</span>
          )}
        </div>
        {editing ? (
          <textarea
            aria-label={t("chat:shared.message")}
            value={editText}
            rows={3}
            onChange={(event) => setEditText(event.target.value)}
          />
        ) : (
          <div className="channels-msg__text">
            <Markdown text={message.text} />
          </div>
        )}
        {message.status === "pending" && !editing && (
          <div className="channels-msg__acts">
            <Button
              disabled={acting}
              onClick={() =>
                void runAction(() => sendMessageNow(message.id, scope))
              }
            >
              {t("chat:channelCard.sendNow")}
            </Button>
            <Button disabled={acting} onClick={() => startEdit(message)}>
              {t("common:general.edit")}
            </Button>
            <Button
              disabled={acting}
              onClick={() =>
                void runAction(() => dropChannelMessage(message.id, scope))
              }
            >
              {t("chat:channelCard.drop")}
            </Button>
          </div>
        )}
        {editing && (
          <div className="channels-msg__acts">
            <Button
              variant="primary"
              disabled={acting || !editText.trim()}
              onClick={() => saveEdit(message)}
            >
              {t("common:general.save")}
            </Button>
            <Button disabled={acting} onClick={() => setEditingId(null)}>
              {t("common:general.cancel")}
            </Button>
          </div>
        )}
      </div>
    );
  }

  const pairTitle = selectedEntry ? pairLabel(selectedEntry, t) : "";
  const empty = entries.length === 0;

  return (
    <>
      <Modal
        variant="action"
        className={`settings-modal${empty ? " channels-modal--empty" : ""}`}
        onClose={onClose}
        data-view={empty || detail ? "detail" : "list"}
        aria-label={t("channelsModal.title")}
      >
        {!empty && (
          <nav
            className="settings-nav channels-nav"
            aria-label={t("channelsModal.title")}
          >
            <ModalHeader title={t("channelsModal.title")} onClose={onClose} />
            {renderGroup(t("channelsModal.thisProject"), thisProject)}
            {renderGroup(t("channelsModal.otherProjects"), otherProjects)}
          </nav>
        )}
        <div className="settings-main channels-main">
          <ModalHeader
            title={selectedEntry ? pairTitle : t("channelsModal.title")}
            onBack={empty ? undefined : () => setDetail(false)}
            onClose={onClose}
          />
          <div className="modal__body channels-body">
            {!selectedEntry || !selectedChannel ? (
              <EmptyState>{t("channelsModal.noChannels")}</EmptyState>
            ) : (
              <>
                <div className="channels-members">
                  {orderedMembers(selectedChannel).map((member, index) => {
                    const label = memberLine(sideOf(member), runOf(member), t);
                    return (
                      <span key={member.id} className="channels-members__row">
                        {index > 0 && (
                          <span
                            className="channels-members__arrow"
                            aria-hidden="true"
                          >
                            →
                          </span>
                        )}
                        {opensRun(
                          member,
                          selectedEntry.scope,
                          runs,
                          currentProject
                        ) ? (
                          <Button
                            variant="link"
                            className="channels-members__member"
                            onClick={() => openMember(member)}
                          >
                            {label}
                          </Button>
                        ) : (
                          <span className="channels-members__member">
                            {label}
                          </span>
                        )}
                      </span>
                    );
                  })}
                </div>
                <div className="channels-bar">
                  <div className="channels-bar__status">
                    <Badge variant={statusVariant(selectedChannel.status)}>
                      {t(`channelsModal.${selectedChannel.status}`)}
                    </Badge>
                    {selectedChannel.status === "open" && (
                      <span
                        className="mono channels-bar__ratio"
                        title={t("common:general.messagesWithoutAUser")}
                      >
                        {selectedChannel.auto_messages}/
                        {selectedChannel.loop_limit}
                      </span>
                    )}
                  </div>
                  <div className="channels-bar__acts">
                    {selectedChannel.status === "open" && (
                      <>
                        <Button
                          size="sm"
                          disabled={acting}
                          onClick={pauseSelected}
                        >
                          {t("channelsModal.pause")}
                        </Button>
                        <Button
                          size="sm"
                          disabled={acting}
                          onClick={() => setConfirmClose(true)}
                        >
                          {t("common:general.close")}
                        </Button>
                      </>
                    )}
                    {selectedChannel.status === "paused" && (
                      <>
                        <Button
                          size="sm"
                          variant="primary"
                          disabled={acting}
                          onClick={resumeSelected}
                        >
                          {t("channelsModal.resume")}
                        </Button>
                        <Button
                          size="sm"
                          disabled={acting}
                          onClick={() => setConfirmClose(true)}
                        >
                          {t("common:general.close")}
                        </Button>
                      </>
                    )}
                  </div>
                </div>
                {actionError && (
                  <StatusText variant="panel-error" role="alert">
                    {actionError}
                  </StatusText>
                )}
                {selectedChannel.status === "paused" && (
                  <p className="channels-paused">
                    {t("channelsModal.pausedHint")}
                  </p>
                )}
                {messagesError ? (
                  <StatusText variant="panel-error">{messagesError}</StatusText>
                ) : messagesLoading ? (
                  <Skeleton label={t("channelsModal.loadingMessages")} />
                ) : messages.length === 0 ? (
                  <EmptyState>{t("channelsModal.noMessages")}</EmptyState>
                ) : (
                  <div
                    className="channels-messages"
                    ref={messagesRef}
                    onScroll={handleMessagesScroll}
                  >
                    {messages.map(renderMessage)}
                  </div>
                )}
              </>
            )}
          </div>
        </div>
      </Modal>
      {confirmClose && (
        <ConfirmDialog
          title={t("channelsModal.closeTitle")}
          body={t("channelsModal.closeBody")}
          confirmLabel={t("common:general.close")}
          danger
          onCancel={() => setConfirmClose(false)}
          onConfirm={closeSelected}
        />
      )}
    </>
  );
}
