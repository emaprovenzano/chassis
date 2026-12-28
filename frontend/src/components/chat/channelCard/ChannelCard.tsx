import "./ChannelCard.scss";
import ChannelKicker from "@/components/chat/channelKicker/ChannelKicker";
import { useEffect, useMemo, useState } from "react";
import type {
  ChannelEvent,
  ChannelScope,
  ChannelTarget,
  ChannelTargetSpec,
  SessionKind,
} from "@/globals/ts/types/DataInterfaces";
import { listChannelTargets } from "@/services/ChannelsService";
import { errorText } from "@/services/ApiErrorService";
import type {
  ConnectionInfo,
  RunSummary,
} from "@/globals/ts/types/ResInterfaces";
import {
  defaultEffort,
  effortOptions,
  KIND_LABELS,
  effortLabel,
} from "@/services/SessionsService";
import {
  buildModelOptions,
  connectionModelSelect,
  offeredModels,
  splitModel,
} from "@/services/ConnectionsModelOptionsService";
import { useTranslation } from "react-i18next";
import i18n from "@/libs/lang/i18n";
import Markdown from "@/components/chat/markdown/Markdown";
import Select from "@/components/ui/select/Select";
import ModelPicker from "@/components/ui/modelPicker/ModelPicker";
import { ChatsCircle } from "@phosphor-icons/react";
import TimelineCard from "@/components/ui/timelineCard/TimelineCard";
import Button from "@/components/ui/button/Button";
import { usePhone } from "@/hooks/usePhone";
import { visibleText } from "@/utils/AcpContentUtils";
import {
  channelTitle,
  eventSides,
  memberLine,
  roleLabel,
} from "@/utils/ChannelLabelUtils";

interface ChannelCardProps {
  item: ChannelEvent;
  currentSessionId: string;
  connections: ConnectionInfo[];
  /** In the dock above the composer: the full draft card, even while it waits in the thread. */
  docked?: boolean;
  /** The dock locks Send and Cancel for a moment after a draft takes its place. */
  actionsDisabled?: boolean;
  /** This project's runs, to name a member's model on its line. */
  runs?: RunSummary[];
  onConfirmDraft: (
    draftId: string,
    target: ChannelTargetSpec,
    text: string,
    scope?: ChannelScope
  ) => Promise<void>;
  onCancelDraft: (draftId: string, scope?: ChannelScope) => Promise<void>;
  onOpenRun: (runId: string) => void;
}

type TargetChoice =
  | { mode: "session"; id: string }
  | {
      mode: "new";
      kind: SessionKind;
      /** ``connection|model``; empty means the connection's default. */
      model: string;
      effort: string;
    };

function initialChoice(item: ChannelEvent): TargetChoice {
  if (item.target?.session) {
    return { mode: "session", id: item.target.session };
  }
  const fresh = item.target?.new;
  const kind: SessionKind = fresh?.kind === "worker" ? "worker" : "reasoning";
  return {
    mode: "new",
    kind,
    model: fresh?.connection ? `${fresh.connection}|${fresh.model ?? ""}` : "",
    effort: fresh?.effort ?? "",
  };
}

function statusLabel(status: string | undefined): string {
  switch (status) {
    case "pending":
      return i18n.t("chat:channelCard.pending");
    case "delivered":
      return i18n.t("chat:channelCard.delivered");
    case "dropped":
      return i18n.t("chat:channelCard.dropped");
    case "draft":
      return i18n.t("chat:channelCard.draft");
    default:
      return status ?? "";
  }
}

/** One channel card: the draft with Send/Cancel, a delivered message, or a state line. */
export default function ChannelCard({
  item,
  currentSessionId,
  connections,
  docked = false,
  actionsDisabled = false,
  runs = [],
  onConfirmDraft,
  onCancelDraft,
  onOpenRun,
}: ChannelCardProps) {
  const { t } = useTranslation("chat");
  const phone = usePhone();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [textOverride, setTextOverride] = useState<string | null>(null);
  const text = textOverride ?? item.text ?? "";
  const setText = setTextOverride;
  const [choice, setChoice] = useState<TargetChoice>(() => initialChoice(item));
  const [targets, setTargets] = useState<ChannelTarget[]>([]);
  const scope: ChannelScope | undefined =
    item.scope === "projects" ? "projects" : undefined;
  /** The last argument of every action, only for a channel between projects. */
  const scopeArg: [] | [ChannelScope] = scope ? [scope] : [];
  const draftName =
    scope === "projects"
      ? t("channelCard.messageToAnotherProject")
      : t("channelCard.channelDraft");

  useEffect(() => {
    if (item.kind !== "draft" || item.scope === "projects") {
      return;
    }
    let active = true;
    listChannelTargets(currentSessionId).then(
      (next) => active && setTargets(next),
      () => undefined
    );
    return () => {
      active = false;
    };
  }, [item.kind, item.scope, currentSessionId]);

  const options = useMemo(() => buildModelOptions(connections), [connections]);
  // A new target starts on the first available connection and model, like the home form.
  const modelValue =
    choice.mode === "new" ? choice.model || options[0]?.value || "" : "";
  const chosen = choice.mode === "new" ? splitModel(modelValue) : null;
  const connectionId = chosen?.connection ?? "";
  /** The connections a new session can start on; picking one takes its first model, as the home does. */
  const connectionOptions = useMemo(
    () =>
      connections
        .filter((connection) => connection.available)
        .map((connection) => ({
          value: connection.id,
          label: connection.label,
        })),
    [connections]
  );
  const modelSelect = useMemo(
    () =>
      connectionModelSelect(
        options,
        connections.find((connection) => connection.id === connectionId),
        t("common:general.agentModel")
      ),
    [options, connections, connectionId, t]
  );
  const modelOptions = modelSelect.options;
  const efforts = useMemo(
    () =>
      effortOptions(connections, chosen?.connection ?? "", chosen?.model ?? ""),
    [connections, chosen?.connection, chosen?.model]
  );
  const connection = connections.find(
    (item) => item.id === (chosen?.connection ?? "")
  );
  // The effort the card shows is the effort Send sends.
  const shownEffort =
    choice.mode === "new"
      ? choice.effort || defaultEffort(efforts, connection?.default_effort)
      : "";

  async function act(run: () => Promise<void>) {
    setBusy(true);
    setError(null);
    try {
      await run();
    } catch (cause) {
      setError(errorText(cause, t("common:general.theChannelActionFailed")));
    } finally {
      setBusy(false);
    }
  }

  function selectTarget(value: string) {
    if (value.startsWith("new:")) {
      const kind = value.slice(4) as SessionKind;
      setChoice({ mode: "new", kind, model: "", effort: "" });
    } else if (value) {
      setChoice({ mode: "session", id: value });
    }
  }

  /** Another connection for the new session: its first model, effort back to that model's default. */
  function selectConnection(id: string) {
    if (choice.mode !== "new") {
      return;
    }
    const connection = connections.find((item) => item.id === id);
    const first = connection ? offeredModels(connection)[0] : undefined;
    const model = first ? `${id}|${first}` : `${id}|`;
    setChoice({ mode: "new", kind: choice.kind, model, effort: "" });
  }

  function selectModel(next: string) {
    if (choice.mode !== "new") {
      return;
    }
    setChoice({ mode: "new", kind: choice.kind, model: next, effort: "" });
  }

  function sendDraft() {
    if (!item.draft_id || !text.trim()) {
      return;
    }
    const target: ChannelTargetSpec =
      item.scope === "projects"
        ? (item.target ?? {})
        : choice.mode === "session"
          ? { session: choice.id }
          : {
              new: {
                kind: choice.kind,
                connection: chosen?.connection,
                model: chosen?.model,
                effort: shownEffort === "default" ? undefined : shownEffort,
              },
            };
    void act(async () => {
      await onConfirmDraft(
        item.draft_id as string,
        target,
        text.trim(),
        ...scopeArg
      );
    });
  }

  if (item.kind === "state") {
    const status = item.status ?? "";
    const label =
      status === "open"
        ? t("common:general.channelOpen")
        : status === "paused"
          ? t("common:general.channelPaused")
          : t("common:general.channelClosed");
    return (
      <div className={`chan-state is-${status}`} role="status">
        <ChannelKicker />
        <span>{t("channelCard.channelIs", { status: label })}</span>
        {item.reason && <span className="chan-reason">· {item.reason}</span>}
      </div>
    );
  }

  // A dropped draft is not waiting any more: it shows as dropped, with no buttons.
  if (
    item.status === "draft" ||
    (item.kind === "draft" && item.status !== "dropped")
  ) {
    if (!docked && item.status === "draft") {
      // The waiting draft has its full card in the dock above the composer; in the
      // thread it is one collapsed line the user can open to read.
      return (
        <TimelineCard
          className="chan-card"
          icon={<ChatsCircle className="ic" aria-hidden="true" />}
          name={draftName}
          reference={item.target?.new?.title ?? item.from_title ?? item.from}
          meta={<span>{t("channelCard.draftWaiting")}</span>}
        >
          <div className="chan-body tcard__pad">
            <div className="chan-text">
              <Markdown text={item.text ?? ""} />
            </div>
          </div>
        </TimelineCard>
      );
    }
    const start = item.target?.new?.start;
    const targetValue =
      choice.mode === "session" ? choice.id : `new:${choice.kind}`;
    const fields = (
      <>
        {item.scope === "projects" ? (
          <div className="chan-field">
            <span>{t("channelCard.target")}</span>
            <span>
              {item.target?.project_name ?? ""} · {item.target?.title ?? ""}
            </span>
          </div>
        ) : (
          <div className="chan-field">
            <span>{t("channelCard.target")}</span>
            <Select
              label={t("channelCard.target")}
              value={targetValue}
              disabled={busy || item.status === "dropped"}
              options={[
                { value: "", label: t("channelCard.pickASession") },
                ...targets.map((target) => ({
                  value: target.id,
                  label: `${target.title} · ${KIND_LABELS[target.kind as SessionKind] ? t(KIND_LABELS[target.kind as SessionKind]) : target.kind}${
                    target.busy ? ` · ${t("channelCard.busy")}` : ""
                  }`,
                })),
                {
                  value: "new:reasoning",
                  label: t("channelCard.newReasoningSession"),
                },
                {
                  value: "new:worker",
                  label: t("channelCard.newWorkerSpecIn"),
                },
              ]}
              onChange={selectTarget}
            />
          </div>
        )}
        {choice.mode === "new" && choice.kind === "worker" && start && (
          <>
            <div className="chan-field">
              <span>{t("channelCard.spec")}</span>
              <span>{item.target?.new?.title ?? start.spec}</span>
            </div>
            <div className="chan-field">
              <span>{t("channelCard.branch")}</span>
              <code>{visibleText(start.branch)}</code>
              <span>{visibleText(start.repos.join(", "))}</span>
            </div>
            <div className="chan-field">
              <span>{t("channelCard.folder")}</span>
              <code>{visibleText(start.folder)}</code>
            </div>
          </>
        )}
        {item.scope !== "projects" && choice.mode === "new" && (
          <div className="chan-fields">
            <div className="chan-field">
              <span>{t("common:general.connection")}</span>
              <Select
                label={t("common:general.connection")}
                value={connectionId}
                disabled={busy || connectionOptions.length === 0}
                options={connectionOptions}
                onChange={selectConnection}
              />
            </div>
            <div className="chan-field">
              <span>{t("common:general.model")}</span>
              <ModelPicker
                variant="single"
                label={t("common:general.model")}
                value={modelValue}
                disabled={busy || modelOptions.length === 0}
                options={
                  modelOptions.length === 0
                    ? [
                        {
                          value: "",
                          label: t("common:general.noModelAvailable"),
                        },
                      ]
                    : modelOptions
                }
                onChange={selectModel}
              />
            </div>
            {efforts.length > 1 && (
              <div className="chan-field">
                <span>{t("common:general.effort")}</span>
                <Select
                  label={t("common:general.effort")}
                  value={shownEffort}
                  disabled={busy}
                  options={efforts.map((option) => ({
                    value: option,
                    label: effortLabel(option),
                  }))}
                  onChange={(next) => setChoice({ ...choice, effort: next })}
                />
              </div>
            )}
          </div>
        )}
      </>
    );
    const textarea = (
      <textarea
        aria-label={t("shared.message")}
        value={text}
        rows={docked ? (phone ? 6 : 8) : 3}
        disabled={busy || item.status === "dropped"}
        onChange={(event) => setText(event.target.value)}
      />
    );
    const reason = item.scope === "projects" && (
      <p className="chan-reason">{t("channelCard.projectsReason")}</p>
    );
    const errorBlock = error && (
      <p className="chan-error" role="alert">
        {error}
      </p>
    );
    const actions = (
      <footer className="chan-acts">
        <Button
          variant="primary"
          disabled={
            busy ||
            actionsDisabled ||
            text.trim().length === 0 ||
            (item.scope !== "projects" && choice.mode === "new" && !chosen)
          }
          onClick={sendDraft}
        >
          {t("channelCard.send")}
        </Button>
        <Button
          disabled={busy || actionsDisabled}
          onClick={() =>
            void act(async () => {
              await onCancelDraft(item.draft_id as string, ...scopeArg);
            })
          }
        >
          {t("channelCard.cancel")}
        </Button>
      </footer>
    );
    if (docked) {
      return (
        <>
          <div className="chan-body chan-dock__content">
            {fields}
            {textarea}
            {reason}
          </div>
          {errorBlock}
          {actions}
        </>
      );
    }
    return (
      <TimelineCard
        className="chan-card"
        aria-label={draftName}
        icon={<ChatsCircle className="ic" aria-hidden="true" />}
        name={draftName}
        reference={item.target?.new?.title ?? item.from_title ?? item.from}
        defaultOpen
      >
        <div className="chan-body tcard__pad">
          {fields}
          {textarea}
          {reason}
          {actions}
          {errorBlock}
        </div>
      </TimelineCard>
    );
  }

  const pending = item.status === "pending";
  const { opener, other } = eventSides(item);
  const reference = channelTitle(opener, other, t);
  const end = (side: typeof opener, className: string) => {
    if (!side.id) {
      return null;
    }
    const run = runs.find((candidate) => candidate.run_id === side.id);
    const label = memberLine(side, run, t);
    const local = item.scope !== "projects" || side.id === currentSessionId;
    return local ? (
      <Button
        variant="link"
        className={className}
        onClick={() => onOpenRun(side.id as string)}
      >
        {label}
      </Button>
    ) : (
      <span className={className}>{label}</span>
    );
  };
  return (
    <TimelineCard
      className={`chan-card is-${item.status ?? "delivered"}`}
      icon={<ChatsCircle className="ic" aria-hidden="true" />}
      name={t("shared.channel")}
      reference={reference}
      result={
        item.status === "dropped"
          ? "fail"
          : item.status === "pending"
            ? null
            : "ok"
      }
      defaultOpen={pending && item.to === currentSessionId}
    >
      <div className="chan-body tcard__pad">
        <div className="chan-ends">
          {end(opener, "chan-from")}
          {end(other, "chan-to")}
          <span className={`chan-st is-${item.status ?? "delivered"}`}>
            {statusLabel(item.status)}
          </span>
        </div>
        <div className="chan-text">
          <Markdown text={item.text ?? ""} />
        </div>
        {pending && (
          <p className="chan-queued-hint">
            {t("channelCard.queuedHint", {
              name: roleLabel(
                item.to_kind,
                t,
                item.scope === "projects" ? item.to_project : undefined
              ),
            })}
          </p>
        )}
        {error && (
          <p className="chan-error" role="alert">
            {error}
          </p>
        )}
        {item.channel_id && (
          <div className="chan-id mono">{item.channel_id}</div>
        )}
      </div>
    </TimelineCard>
  );
}
