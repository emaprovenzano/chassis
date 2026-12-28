import "./RunRow.scss";
import type { CSSProperties } from "react";
import { DotsThree, LinkSimple, PushPin } from "@phosphor-icons/react";
import type { RunSummary } from "@/globals/ts/types/ResInterfaces";
import { externalLabel, isExternal } from "@/services/RunsExternalService";
import Badge, { type BadgeVariant } from "@/components/ui/badge/Badge";
import {
  displayStatus,
  isRunActive,
  repoLabel,
  runTitle,
} from "@/services/RunsService";
import { useTranslation } from "react-i18next";
import i18n from "@/libs/lang/i18n";
import { KIND_LABELS } from "@/services/SessionsService";
import { useModelName } from "@/hooks/useModelName";
import RenameInput from "@/components/sessions/renameInput/RenameInput";
import ListRow from "@/components/ui/listRow/ListRow";
import { useStartingSession } from "@/contexts/StartingSessionContext";

export interface RunRowProps {
  run: RunSummary;
  selected: boolean;
  fetchedAt: number;
  nowMs: number;
  renaming?: boolean;
  renameValue?: string;
  onRenameChange?: (value: string) => void;
  onRenameCommit?: () => void;
  onRenameCancel?: () => void;
  onSelect: () => void;
  /** Right-click and the actions button; the row has neither when absent. */
  onContextMenu?: (x: number, y: number) => void;
  /** Orchestrator dot color; ``null`` renders a hollow dot, ``undefined`` no dot. */
  dotColor?: string | null;
  /** The project of a row in the all-projects overview. */
  projectName?: string;
  /** Title of the orchestrator a sub-shell belongs to. */
  orchestratorTitle?: string | null;
  highlighted?: boolean;
  /** Waiting for the user and not read yet ("Tocca a te"). */
  yourTurn?: boolean;
  /** Select mode: a checkbox replaces opening the row; pinned rows cannot be ticked. */
  selectMode?: boolean;
  checked?: boolean;
  onToggle?: () => void;
  /** An open channel of this session, with the messages still waiting. */
  channel?: { pending: number };
}

/** The role of the session in one word; nothing for an external run or a draft. */
function kindWord(run: RunSummary): string | null {
  const kind = run.session_kind;
  return kind === "reasoning" || kind === "worker"
    ? i18n.t(KIND_LABELS[kind])
    : null;
}

/** The state of a session in words: what it does now, or what the user can do next. */
type RowState =
  | "approval"
  | "working"
  | "yourTurn"
  | "new"
  | "open"
  | "closed"
  | "error"
  | "lost";

function rowState(run: RunSummary, yourTurn: boolean): RowState {
  const status = displayStatus(run);
  if (status === "waiting") {
    return "approval";
  }
  if (yourTurn) {
    return "yourTurn";
  }
  if (status === "running") {
    return "working";
  }
  if (status === "error" || status === "lost") {
    return status;
  }
  // live, not working, not waiting, not the user's turn
  if (!isRunActive(run)) {
    return "closed";
  }
  // it has answered at least once and the user has read it; "new" only before its first turn
  return typeof run.last_result_seq === "number" ? "open" : "new";
}

const STATE_VARIANT: Record<RowState, BadgeVariant> = {
  approval: "attention",
  yourTurn: "attention",
  working: "info",
  new: "neutral",
  open: "neutral",
  closed: "neutral",
  error: "danger",
  lost: "danger",
};

/** Connection and full model id; an external run also says where it was opened. */
function modelTooltip(run: RunSummary): string {
  const parts = [run.connection, run.model].filter(Boolean).join(" · ");
  return isExternal(run)
    ? `${i18n.t("common:general.openedOutsideChassis")} (${externalLabel(run)})${parts ? ` · ${parts}` : ""}`
    : parts;
}

export default function RunRow({
  run,
  selected,
  renaming,
  renameValue,
  onRenameChange,
  onRenameCommit,
  onRenameCancel,
  onSelect,
  onContextMenu,
  dotColor,
  projectName,
  orchestratorTitle,
  highlighted,
  yourTurn = false,
  selectMode = false,
  checked = false,
  onToggle,
  channel,
}: RunRowProps) {
  const { t } = useTranslation("sessions");
  const repo = repoLabel(run);
  const modelNamed = useModelName();
  const status = displayStatus(run);
  const state = rowState(run, yourTurn);
  const starting = useStartingSession();
  const startingHere = starting?.runId === run.run_id && starting.done !== true;
  const title = runTitle(run);

  return (
    <ListRow
      role="option"
      aria-selected={selected}
      selected={selected}
      attention={status === "waiting"}
      highlighted={highlighted}
      title={title}
      onClick={selectMode ? onToggle : onSelect}
      onContextMenu={
        onContextMenu &&
        ((event) => {
          event.preventDefault();
          onContextMenu(event.clientX, event.clientY);
        })
      }
    >
      <span className="l1">
        {selectMode && (
          <input
            type="checkbox"
            className="row-check"
            aria-label={t("runRow.select", { title })}
            checked={checked}
            disabled={run.pinned === true}
            onClick={(event) => event.stopPropagation()}
            onChange={() => onToggle?.()}
          />
        )}
        {dotColor !== undefined && (
          <span
            className={`odot${dotColor === null ? " hollow" : ""}`}
            style={
              dotColor === null
                ? undefined
                : ({ "--oc": dotColor } as CSSProperties)
            }
            aria-hidden="true"
          />
        )}
        {renaming ? (
          <RenameInput
            label={t("runRow.rename", { title })}
            value={renameValue ?? ""}
            onChange={(value) => onRenameChange?.(value)}
            onCommit={() => onRenameCommit?.()}
            onCancel={() => onRenameCancel?.()}
          />
        ) : (
          <span className="t">{title}</span>
        )}
        {channel && (
          <Badge
            variant="accent"
            title={
              channel.pending > 0
                ? t("runRow.messagesWaitingInA", { n: channel.pending })
                : t("runRow.openChannel")
            }
            aria-label={
              channel.pending > 0
                ? t("runRow.messagesWaitingInA", { n: channel.pending })
                : t("runRow.openChannel")
            }
          >
            <LinkSimple className="ic" aria-hidden="true" />
            {channel.pending > 0 && channel.pending}
          </Badge>
        )}
        {run.pinned && (
          <PushPin
            className="ic pin"
            weight="fill"
            aria-label={t("runRow.pinned")}
          />
        )}
        {run.done_pending_check === true && (
          <Badge variant="info" title={t("runRow.theWorkerSentIts")}>
            {t("runRow.reportSent")}
          </Badge>
        )}
        {!renaming && onContextMenu && (
          <button
            type="button"
            className="row-more"
            aria-label={t("runRow.actionsFor", { title })}
            title={t("common:general.actions")}
            onClick={(event) => {
              event.stopPropagation();
              const rect = event.currentTarget.getBoundingClientRect();
              onContextMenu(rect.left, rect.bottom + 4);
            }}
          >
            <DotsThree className="ic" weight="bold" aria-hidden="true" />
          </button>
        )}
      </span>
      <span className="l2">
        <Badge variant={startingHere ? "info" : STATE_VARIANT[state]}>
          {startingHere ? t("runRow.starting") : t(`runRow.state.${state}`)}
        </Badge>
        <span className="l2__what" title={modelTooltip(run)}>
          {[
            kindWord(run),
            run.model ? modelNamed(run.connection, run.model) : null,
          ]
            .filter(Boolean)
            .join(" · ")}
        </span>
        {orchestratorTitle && (
          <span
            className="orch-name"
            title={t("runRow.orchestrator", {
              title: orchestratorTitle,
            })}
          >
            {orchestratorTitle}
          </span>
        )}
      </span>
      {(projectName || run.repo) && (
        <span className="l2 tick">
          <span>{projectName ?? repo}</span>
        </span>
      )}
    </ListRow>
  );
}
