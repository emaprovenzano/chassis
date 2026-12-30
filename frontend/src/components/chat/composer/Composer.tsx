import "./Composer.scss";
import { useRef, useState, type KeyboardEvent } from "react";
import { usePersistedDraft } from "@/hooks/usePersistedDraft";
import { readyAttachmentIds, useAttachments } from "@/hooks/useAttachments";
import { ShieldCheck, Sparkle } from "@phosphor-icons/react";
import {
  defaultEffort,
  interruptSession,
  sendMessage,
  setPermissionMode,
  setSessionEffort,
  effortLabel,
} from "@/services/SessionsService";
import type { PermissionMode } from "@/globals/ts/types/DataInterfaces";
import type { RunSummary } from "@/globals/ts/types/ResInterfaces";
import { displayStatus } from "@/services/RunsService";
import {
  PERMISSION_MODES,
  permissionModeFrom,
  permissionModeHint,
  permissionModeLabel,
} from "@/services/SessionsPrefsService";
import { useComposerSuggestions } from "@/hooks/useComposerSuggestions";
import ComposerBox from "@/components/chat/composerBox/ComposerBox";
import { useTranslation } from "react-i18next";
import { OpRes } from "@/utils/enums/ActionOps";
import Select from "@/components/ui/select/Select";
import { useModelName } from "@/hooks/useModelName";
import { KIND_LABELS } from "@/services/SessionsService";
import ContextReadout from "@/components/chat/contextReadout/ContextReadout";

interface ComposerProps {
  sessionId: string;
  summary: RunSummary;
  /** The efforts the current model offers; the dropdown shows only when there are several. */
  efforts?: string[];
  /** The permission modes the agent really has; all three when unknown. */
  permissionModes?: PermissionMode[];
  /** The section the model is filed under by its agent ("OpenCode Go"). */
  modelSection?: string | null;
  /** The connection's harness label, the source shown on the agent's command rows. */
  agentSource?: string;
  /** Whether this is a Trusted project: auto is offered only there. */
  trusted?: boolean;
}

/**
 * Chat composer: Enter sends, Shift+Enter inserts a newline; while a turn is
 * running the send button becomes Stop (interrupt). Also hosts the per-session
 * permission-mode selector and the context/turns readout.
 */
export default function Composer({
  sessionId,
  summary,
  efforts = [],
  permissionModes = [...PERMISSION_MODES],
  modelSection = null,
  agentSource = "",
  trusted = true,
}: ComposerProps) {
  const { t } = useTranslation("chat");
  const [draft, setDraft] = usePersistedDraft(sessionId);
  const attachments = useAttachments(sessionId);
  const [mode, setMode] = useState<PermissionMode>(() =>
    permissionModeFrom(summary.permission_mode)
  );
  const [sending, setSending] = useState(false);
  const [stopping, setStopping] = useState(false);
  const [savingMode, setSavingMode] = useState(false);
  const [savingEffort, setSavingEffort] = useState(false);
  const textareaRef = useRef<HTMLTextAreaElement>(null);

  const sug = useComposerSuggestions(draft, setDraft, textareaRef, {
    commands: summary.available_commands ?? [],
    source: agentSource,
  });
  const modelNamed = useModelName();

  const status = displayStatus(summary);
  const busy = status === "running" || status === "waiting";
  const readyIds = readyAttachmentIds(attachments.items);
  const canSend =
    (draft.trim().length > 0 || readyIds.length > 0) &&
    !busy &&
    !sending &&
    !attachments.uploading &&
    !attachments.failed;
  const reported =
    summary.config_options?.effort ?? summary.config_options?.thought_level;
  const [picked, setPicked] = useState<string | null>(null);
  // The value the server reports wins as soon as it changes (also from another window); until
  // then the one just picked is shown.
  const [seenReported, setSeenReported] = useState(reported);
  if (seenReported !== reported) {
    setSeenReported(reported);
    setPicked(null);
  }
  const effort =
    picked ??
    (reported && efforts.includes(String(reported))
      ? String(reported)
      : defaultEffort(efforts));
  // What this session is, as plain text: chosen at the start, not changed here.
  const kind =
    summary.session_kind === "reasoning" || summary.session_kind === "worker"
      ? summary.session_kind
      : null;
  const sessionLine = [
    kind ? t(KIND_LABELS[kind]) : null,
    summary.model ? modelNamed(summary.connection, summary.model) : null,
    // Which section of the agent the model comes from: the Go plan or credits.
    summary.model ? modelSection : null,
  ].filter(Boolean);
  // The modes this agent really has; a saved mode it no longer offers stays listed so it shows.
  const allowedModes = trusted
    ? permissionModes
    : permissionModes.filter((item) => item !== "auto");
  const modes = allowedModes.includes(mode)
    ? allowedModes
    : [...allowedModes, mode].filter((item) => trusted || item !== "auto");

  async function send() {
    if (!canSend) {
      return;
    }
    const text = draft.trim();
    const ids = readyAttachmentIds(attachments.items);
    setSending(true);
    const sent =
      ids.length > 0
        ? await sendMessage(sessionId, text, ids)
        : await sendMessage(sessionId, text);
    if (sent === OpRes.success) {
      setDraft("");
      attachments.clear();
    }
    setSending(false);
  }

  async function stop() {
    if (stopping) {
      return;
    }
    setStopping(true);
    await interruptSession(sessionId);
    setStopping(false);
  }

  async function changeMode(next: PermissionMode) {
    if (next === mode || savingMode) {
      return;
    }
    const previous = mode;
    setMode(next);
    setSavingMode(true);
    if ((await setPermissionMode(sessionId, next)) === OpRes.fail) {
      setMode(previous);
    }
    setSavingMode(false);
  }

  async function changeEffort(next: string) {
    if (next === effort || savingEffort) {
      return;
    }
    setPicked(next);
    setSavingEffort(true);
    if ((await setSessionEffort(sessionId, next)) === OpRes.fail) {
      setPicked(null);
    }
    setSavingEffort(false);
  }

  function handleKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (sug.handleKeyDown(event)) {
      return;
    }
    if (
      event.key !== "Enter" ||
      event.shiftKey ||
      event.nativeEvent.isComposing
    ) {
      return;
    }
    event.preventDefault();
    void send();
  }

  return (
    <div className="comp">
      <ComposerBox
        draft={draft}
        onDraft={setDraft}
        sug={sug}
        textareaRef={textareaRef}
        attachments={attachments}
        placeholder={t("composer.writeAMessageFor")}
        rows={1}
        onKeyDown={handleKeyDown}
        send={{
          canSend,
          onSend: () => void send(),
          label: t("composer.sendMessage"),
          title: t("composer.sendEnter"),
        }}
        stop={busy ? { stopping, onStop: () => void stop() } : undefined}
      />
      <div className="comp-line">
        <span className="comp-line__l" title={summary.model || undefined}>
          {sessionLine.join(" · ")}
        </span>
        <span className="comp-line__r">
          {efforts.length > 1 && (
            <Select
              size="sm"
              label={t("common:general.effort")}
              title={t("common:general.reasoningEffort")}
              value={effort}
              disabled={savingEffort || busy}
              icon={<Sparkle className="ic" aria-hidden="true" />}
              options={efforts.map((item) => ({
                value: item,
                label: effortLabel(item),
              }))}
              onChange={(next) => void changeEffort(next)}
            />
          )}
          {modes.length > 1 && (
            <Select
              size="sm"
              className="comp-line__mode"
              label={t("composer.permissionMode")}
              value={mode}
              disabled={savingMode}
              icon={<ShieldCheck className="ic" aria-hidden="true" />}
              title={permissionModeHint(mode, summary.auto_review)}
              options={modes.map((item) => ({
                value: item,
                label: permissionModeLabel(item),
                title: permissionModeHint(item, summary.auto_review),
              }))}
              onChange={(next) => void changeMode(next as PermissionMode)}
            />
          )}
          <ContextReadout summary={summary} />
        </span>
      </div>
    </div>
  );
}
