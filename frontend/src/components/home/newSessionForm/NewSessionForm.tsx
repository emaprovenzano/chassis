import "./NewSessionForm.scss";
import {
  Fragment,
  useEffect,
  useMemo,
  useRef,
  useState,
  type KeyboardEvent,
} from "react";
import { usePersistedDraft } from "@/hooks/usePersistedDraft";
import {
  readyAttachmentIds,
  readyAttachmentInfos,
  useAttachments,
} from "@/hooks/useAttachments";
import { ShieldCheck, Sparkle } from "@phosphor-icons/react";
import type {
  AttachmentInfo,
  PermissionMode,
  SessionKind,
  TodoItem,
} from "@/globals/ts/types/DataInterfaces";
import type {
  ConnectionInfo,
  RunSummary,
} from "@/globals/ts/types/ResInterfaces";
import { createSession, sendFirstMessage } from "@/services/SessionsService";
import { useComposerSuggestions } from "@/hooks/useComposerSuggestions";
import ComposerBox from "@/components/chat/composerBox/ComposerBox";
import { eyebrowParts } from "@/utils/EyebrowUtils";
import {
  buildModelOptions,
  connectionModelSelect,
  firstChoice,
  offeredModels,
  pickModel,
  splitModel,
  startModel,
} from "@/services/ConnectionsModelOptionsService";
import { errorText } from "@/services/ApiErrorService";
import {
  KIND_HINTS,
  KIND_LABELS,
  defaultEffort,
  effortOptions,
  rememberChoice,
  rememberedChoice,
  effortLabel,
} from "@/services/SessionsService";
import { permissionModesOf } from "@/services/ConnectionsCapabilitiesService";
import {
  permissionModeHint,
  permissionModeLabel,
} from "@/services/SessionsPrefsService";
import { linkTodoSession } from "@/services/TodosService";
import NextTodos from "@/components/todo/nextTodos/NextTodos";
import type { TodoStart } from "@/components/todo/startTodoDialog/StartTodoDialog";
import {
  defaultLayout,
  todoPrompt,
  type ProjectLayout,
} from "@/services/TodosService";
import Select from "@/components/ui/select/Select";
import ModelPicker from "@/components/ui/modelPicker/ModelPicker";
import { useTranslation } from "react-i18next";
import Badge from "@/components/ui/badge/Badge";
import Tabs from "@/components/ui/tabs/Tabs";
import Button from "@/components/ui/button/Button";
import StatusText from "@/components/ui/statusText/StatusText";
import Hint from "@/components/ui/hint/Hint";

interface NewSessionFormProps {
  projectName: string;
  /** Repos and meta dir of the project, for the context file of a todo. */
  layout?: ProjectLayout;
  /** Name shown in the greeting; empty until the backend answers. */
  userName?: string;
  /** Branch shown in the eyebrow, when known. */
  branch?: string | null;
  /** Open orchestrators waiting for the user. */
  needsYou?: number;
  connections: ConnectionInfo[];
  /** The catalog is still being read: an empty list means "not yet", not "none". */
  connectionsLoading?: boolean;
  /** A session is starting: the page shows the message and the stages at once. */
  onStarting?: (start: {
    text: string;
    agent: string;
    connection: string;
    attachments?: AttachmentInfo[];
  }) => void;
  /** The session exists: open it now, the first message is on its way. */
  onCreated: (run: RunSummary) => void;
  /** The first turn answered: the session is a normal one. */
  onStarted?: () => void;
  /** The start failed: back to the form, the text kept, this error shown. */
  onStartFailed?: (message: string) => void;
  /** The error of a start that came back to the form. */
  startError?: string | null;
  /** Started from a todo: the task is pinned and the first message is prefilled. */
  todo?: TodoItem | null;
  /** Session type and model picked in the start dialog. */
  start?: TodoStart | null;
  /** Leave the todo init screen without creating anything. */
  onCancelTodo?: () => void;
  /** The todo stored its reference after a retry: the board is read again. */
  onTodoRelinked?: () => void;
  /** Whether this is a Trusted project: auto is offered only there. */
  trusted?: boolean;
}

/** Idle home: the box that starts a session; Enter or the arrow creates it and sends it. */
export default function NewSessionForm({
  projectName,
  layout = defaultLayout(projectName),
  userName = "",
  branch = null,
  needsYou = 0,
  connections,
  connectionsLoading = false,
  onStarting,
  onCreated,
  onStarted,
  onStartFailed,
  startError = null,
  todo = null,
  start = null,
  onCancelTodo,
  onTodoRelinked,
  trusted = true,
}: NewSessionFormProps) {
  const { t } = useTranslation("common");
  const [kind, setKind] = useState<SessionKind>(start?.kind ?? "reasoning");
  const [override, setOverride] = useState<string | null>(start?.model ?? null);
  const [effortOverride, setEffortOverride] = useState<string | null>(
    start?.effort ?? null
  );
  const [permissionOverride, setPermissionOverride] =
    useState<PermissionMode | null>(null);
  const draftKey = todo ? `todo-${todo.id}` : "home";
  const [draft, setDraft] = usePersistedDraft(
    draftKey,
    todo ? todoPrompt(todo, layout) : ""
  );
  const attachments = useAttachments(draftKey);
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  // A start that came back here: the error the page kept when the form was unmounted.
  const shownError = error ?? startError;
  const textareaRef = useRef<HTMLTextAreaElement>(null);

  const options = useMemo(() => buildModelOptions(connections), [connections]);
  const remembered = useMemo(
    () => rememberedChoice(projectName, kind),
    [projectName, kind]
  );
  // The remembered choice picks the connection; if that connection has a default, its
  // model and effort apply. Else the remembered model, else the first of the first connection.
  const rememberedConnection = connections.find(
    (item) =>
      item.available &&
      item.id === splitModel(remembered?.model ?? "")?.connection
  );
  const connectionChoice =
    rememberedConnection?.default_model &&
    offeredModels(rememberedConnection).includes(
      rememberedConnection.default_model
    )
      ? `${rememberedConnection.id}|${rememberedConnection.default_model}`
      : null;
  const usesConnectionDefault = override === null && connectionChoice !== null;
  // A model picked here that a new list no longer offers: the field is emptied, not silently
  // moved to another model. The same for the model this project remembers when the
  // agent stopped offering it: the picker says so and asks for another.
  const modelGone =
    override !== null && !options.some((option) => option.value === override);
  const rememberedGone =
    override === null &&
    !!remembered?.model &&
    !options.some((option) => option.value === remembered.model);
  const gone = !connectionsLoading && (modelGone || rememberedGone);
  const selected = gone
    ? ""
    : pickModel(
        options,
        override ?? connectionChoice ?? remembered?.model ?? null,
        firstChoice(connections)
      );
  // Keep the connection the gone model belonged to: its other models stay one click away.
  const chosen = splitModel(
    gone ? (override ?? remembered?.model ?? "") : selected
  );
  const connectionId = chosen?.connection ?? "";
  const connectionDefault = connections.find(
    (item) => item.id === connectionId
  );
  const autoReview = connectionDefault?.capabilities?.auto_review === true;
  const sug = useComposerSuggestions(draft, setDraft, textareaRef, {
    commands: connectionDefault?.commands ?? [],
    source: connectionDefault?.harness_label,
  });
  /** The connection dropdown: the ones a session can start on, the agent's own label. */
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
  /** The model dropdown: only the models of the chosen connection, named as the model. */
  const modelSelect = useMemo(
    () =>
      connectionModelSelect(
        options,
        connectionDefault,
        t("general.agentModel")
      ),
    [options, connectionDefault, t]
  );
  const modelOptions = modelSelect.options;
  const efforts = effortOptions(
    connections,
    chosen?.connection ?? "",
    chosen?.model ?? ""
  );
  const effort =
    effortOverride && efforts.includes(effortOverride)
      ? effortOverride
      : !usesConnectionDefault &&
          remembered &&
          efforts.includes(remembered.effort)
        ? remembered.effort
        : defaultEffort(efforts, connectionDefault?.default_effort);
  const availableModes = permissionModesOf(connections, connectionId);
  const permissionModes = trusted
    ? availableModes
    : availableModes.filter((mode) => mode !== "auto");
  // The mode the user picked, else auto for a worker when offered.
  const permissionMode =
    permissionOverride && permissionModes.includes(permissionOverride)
      ? permissionOverride
      : kind === "worker" && permissionModes.includes("auto")
        ? "auto"
        : "default";

  useEffect(() => {
    const field = textareaRef.current;
    if (todo && field) {
      field.setSelectionRange(field.value.length, field.value.length);
    }
  }, [todo]);
  const readyIds = readyAttachmentIds(attachments.items);
  const canSend =
    (draft.trim().length > 0 || readyIds.length > 0) &&
    !sending &&
    !gone &&
    !attachments.uploading &&
    !attachments.failed;

  function keepChoice(model: string, value: string) {
    const parts = splitModel(model);
    rememberChoice(projectName, kind, {
      model: parts ? `${parts.connection}|${parts.model}` : model,
      effort: value,
    });
  }

  /** Another connection: its model for this kind if it belongs to it, else its first, effort reset. */
  function changeConnection(id: string) {
    const connection = connections.find((item) => item.id === id);
    if (!connection) {
      return;
    }
    // The remembered model when it belongs to the new connection, else that connection's first.
    const models = offeredModels(connection);
    const preferred = remembered ? splitModel(remembered.model) : null;
    const keepsRemembered =
      preferred?.connection === id &&
      (models.length === 0 || models.includes(preferred.model));
    const next = keepsRemembered
      ? `${id}|${preferred!.model}`
      : `${id}|${startModel(connection)}`;
    const following = effortOptions(
      connections,
      id,
      splitModel(next)?.model ?? ""
    );
    setOverride(next);
    setEffortOverride(null);
    setPermissionOverride(null);
    keepChoice(next, defaultEffort(following, connection.default_effort));
  }

  function changeModel(next: string) {
    const parts = splitModel(next);
    const following = effortOptions(
      connections,
      parts?.connection ?? "",
      parts?.model ?? ""
    );
    setOverride(next);
    setEffortOverride(null);
    keepChoice(
      next,
      defaultEffort(following, connectionDefault?.default_effort)
    );
  }

  function changeEffort(next: string) {
    setEffortOverride(next);
    keepChoice(selected, next);
  }

  async function submit() {
    if (!canSend || !chosen) {
      return;
    }
    setSending(true);
    setError(null);
    const text = draft.trim();
    const ids = readyAttachmentIds(attachments.items);
    const files = readyAttachmentInfos(attachments.items);
    // The session page opens at once: the message and the stages, while the agent starts.
    onStarting?.({
      text,
      agent: connectionDefault?.label ?? chosen.connection,
      connection: chosen.connection,
      ...(files.length > 0 ? { attachments: files } : {}),
    });
    let run: RunSummary;
    try {
      run = await createSession({
        // A worker is a normal session with the worker tag (user 2026-10-30): no spec
        // draft and no worktree; a spec named in the text is just part of the message.
        kind,
        connection: chosen.connection,
        model: chosen.model,
        effort,
        permission_mode: permissionMode,
      });
    } catch (cause) {
      const message = errorText(
        cause,
        t("home:newSessionForm.couldNotCreateThe")
      );
      setError(message);
      setSending(false);
      onStartFailed?.(message);
      return;
    }
    keepChoice(selected, effort);
    onCreated(run);
    const failure =
      ids.length > 0
        ? await sendFirstMessage(run.run_id, text, ids)
        : await sendFirstMessage(run.run_id, text);
    if (failure) {
      // A first turn the agent refused: no session was left, the form keeps its message.
      setError(failure);
      setSending(false);
      onStartFailed?.(failure);
      return;
    }
    setDraft("");
    attachments.clear();
    if (todo) {
      await linkTodoSession(todo.id, run.run_id, () => onTodoRelinked?.());
    }
    setSending(false);
    onStarted?.();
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
    void submit();
  }

  return (
    <section className="home-idle" aria-label={t("general.newSession")}>
      <div className="home-hello">
        <p className="home-eyebrow">
          {eyebrowParts(projectName, branch, needsYou).map(
            (part, index, all) => (
              <Fragment key={part}>
                <span
                  className={
                    index === all.length - 1 && needsYou > 0
                      ? "need"
                      : undefined
                  }
                >
                  {part}
                </span>
                {index < all.length - 1 && <span aria-hidden="true">·</span>}
              </Fragment>
            )
          )}
        </p>
        {todo ? (
          <section className="todo-pin" aria-label={t("general.todo")}>
            <div className="todo-pin__head">
              <span className={`todo-p todo-p${todo.priority ?? 2}`}>
                P{todo.priority ?? 2}
              </span>
              <span className="todo-id mono">{todo.id}</span>
              <Button
                variant="link"
                className="todo-pin__cancel"
                onClick={() => onCancelTodo?.()}
              >
                {t("general.cancel")}
              </Button>
            </div>
            <h1 className="todo-pin__title">{todo.title}</h1>
            {todo.see && (
              <Badge mono className="todo-pin__see">
                {todo.see}
              </Badge>
            )}
          </section>
        ) : (
          <h1 className="home-title">
            <span>
              {userName
                ? t("home:newSessionForm.hi", { name: userName })
                : t("home:newSessionForm.hi2")}
            </span>
            <em>{t("home:newSessionForm.whatAreWeWorking")}</em>
          </h1>
        )}
      </div>
      <>
        <div className="home-form home-start">
          <div className="home-kind">
            <Tabs
              variant="segmented"
              className="seg-kind"
              label={t("general.sessionType")}
              value={kind}
              onChange={(item) => {
                // The current choice stays; the remembered one only seeds the first render.
                setKind(item);
                setOverride(selected);
                setEffortOverride(effort);
                setPermissionOverride(null);
              }}
              items={(["reasoning", "worker"] as SessionKind[]).map((item) => ({
                id: item,
                label: t(KIND_LABELS[item]),
                title: t(KIND_HINTS[item]),
              }))}
            />
          </div>
          <ComposerBox
            draft={draft}
            onDraft={setDraft}
            sug={sug}
            textareaRef={textareaRef}
            attachments={attachments}
            placeholder={
              todo
                ? t("home:newSessionForm.addDetailsForThis")
                : kind === "worker"
                  ? t("home:newSessionForm.describeTheTaskOr")
                  : t("home:newSessionForm.describeTheTaskFor")
            }
            rows={3}
            autoFocus
            onKeyDown={handleKeyDown}
            send={{
              canSend,
              onSend: () => void submit(),
              label: t("general.startSession"),
              title: t("home:newSessionForm.startEnter"),
            }}
            barClassName="home-bar"
          />
          <div className="home-tools">
            <div className="home-tools__effort">
              {efforts.length > 1 && (
                <Select
                  label={t("general.effort")}
                  title={t("general.reasoningEffort")}
                  icon={<Sparkle className="ic" aria-hidden="true" />}
                  value={effort}
                  options={efforts.map((item) => ({
                    value: item,
                    label: effortLabel(item),
                  }))}
                  onChange={changeEffort}
                />
              )}
              <Select
                label={t("chat:composer.permissionMode")}
                title={permissionModeHint(permissionMode, autoReview)}
                icon={<ShieldCheck className="ic" aria-hidden="true" />}
                value={permissionMode}
                options={permissionModes.map((item) => ({
                  value: item,
                  label: permissionModeLabel(item),
                  title: permissionModeHint(item, autoReview),
                }))}
                onChange={(next) =>
                  setPermissionOverride(next as PermissionMode)
                }
              />
            </div>
            <div className="home-tools__models">
              {connectionOptions.length > 0 && (
                <Select
                  label={t("general.connection")}
                  title={t("general.connection")}
                  value={connectionId}
                  options={connectionOptions}
                  onChange={changeConnection}
                />
              )}
              <div className="home-tools__model">
                <ModelPicker
                  variant="single"
                  label={t("general.model")}
                  title={t("general.model")}
                  value={selected}
                  disabled={modelOptions.length === 0}
                  placeholder={gone ? t("general.chooseAModel") : undefined}
                  options={
                    gone
                      ? modelOptions
                      : modelOptions.length === 0
                        ? [
                            {
                              value: "",
                              label: connectionsLoading
                                ? t("general.loading")
                                : t("general.noModelAvailable"),
                            },
                          ]
                        : modelOptions
                  }
                  onChange={changeModel}
                />
                {gone && (
                  <StatusText variant="form-error" role="alert">
                    {t("general.thisModelIsNo")}
                  </StatusText>
                )}
              </div>
            </div>
          </div>
        </div>
      </>
      {connectionDefault?.models_stale && (
        <Hint>{t("general.theModelListWas")}</Hint>
      )}
      {!todo && <NextTodos />}
      {shownError && (
        <StatusText variant="panel-error" role="alert">
          {shownError}
        </StatusText>
      )}
    </section>
  );
}
