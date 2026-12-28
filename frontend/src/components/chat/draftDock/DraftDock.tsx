import "./DraftDock.scss";
import { useEffect, useRef, useState, type FocusEvent } from "react";
import { useTranslation } from "react-i18next";
import { ChatsCircle } from "@phosphor-icons/react";
import type {
  ChannelEvent,
  ChannelScope,
  ChannelTargetSpec,
} from "@/globals/ts/types/DataInterfaces";
import type {
  ConnectionInfo,
  RunSummary,
} from "@/globals/ts/types/ResInterfaces";
import ChannelCard from "@/components/chat/channelCard/ChannelCard";
import Tabs from "@/components/ui/tabs/Tabs";

const LOCK_MS = 500;

interface DraftDockProps {
  draftsWaiting: ChannelEvent[];
  currentSessionId: string;
  connections: ConnectionInfo[];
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

function draftId(item: ChannelEvent): string {
  return item.draft_id ?? "";
}

/** `target.new.title`, else `target.title`, else `from_title`, else `from`; across projects prefixed. */
function draftTitle(item: ChannelEvent): string {
  const title =
    item.target?.new?.title ??
    item.target?.title ??
    item.from_title ??
    item.from ??
    "";
  if (item.scope === "projects" && item.target?.project_name) {
    return `${item.target.project_name} · ${title}`;
  }
  return title;
}

function draftName(item: ChannelEvent, t: (key: string) => string): string {
  return item.scope === "projects"
    ? t("channelCard.messageToAnotherProject")
    : t("channelCard.channelDraft");
}

/** After a removal: the next tab in the old order, else the previous one. */
function nextSelection(
  previousIds: string[],
  nextIds: string[],
  removed: string
): string | null {
  if (nextIds.length === 0) {
    return null;
  }
  const at = previousIds.indexOf(removed);
  if (at >= 0) {
    for (let index = at + 1; index < previousIds.length; index += 1) {
      if (nextIds.includes(previousIds[index])) {
        return previousIds[index];
      }
    }
    for (let index = at - 1; index >= 0; index -= 1) {
      if (nextIds.includes(previousIds[index])) {
        return previousIds[index];
      }
    }
  }
  return nextIds[0];
}

/**
 * The waiting channel drafts above the composer: one box with its head, the selected draft content
 * and its Send / Cancel actions. With more drafts each is a tab above one visible panel; every
 * draft stays mounted so its edits, connection, model and effort survive a tab change.
 */
export default function DraftDock({
  draftsWaiting,
  currentSessionId,
  connections,
  runs = [],
  onConfirmDraft,
  onCancelDraft,
  onOpenRun,
}: DraftDockProps) {
  const { t } = useTranslation("chat");
  const ids = draftsWaiting.map(draftId);
  const [selectedId, setSelectedId] = useState<string | null>(
    () => ids[0] ?? null
  );
  const [lockedId, setLockedId] = useState<string | null>(null);
  const previousIdsRef = useRef<string[]>(ids);
  const dockRef = useRef<HTMLDivElement>(null);
  const focusInsideRef = useRef(false);
  const focusTargetRef = useRef<string | null>(null);
  const lockTimer = useRef<number | null>(null);
  const activeId =
    selectedId && ids.includes(selectedId) ? selectedId : (ids[0] ?? null);
  const hasTabs = draftsWaiting.length > 1;

  useEffect(() => {
    const previousIds = previousIdsRef.current;
    const nextIds = draftsWaiting.map(draftId);
    previousIdsRef.current = nextIds;
    const removed = nextIds.length < previousIds.length;
    if (nextIds.length === 0) {
      if (lockTimer.current !== null) {
        window.clearTimeout(lockTimer.current);
        lockTimer.current = null;
      }
      return;
    }
    /* eslint-disable react-hooks/set-state-in-effect -- a draft arriving or leaving the event list moves the selection */
    if (selectedId === null || previousIds.length === 0) {
      if (selectedId !== nextIds[0]) {
        setSelectedId(nextIds[0]);
      }
      return;
    }
    if (nextIds.includes(selectedId)) {
      // A draft left while another tab was selected: keep focus unless its control unmounted.
      if (
        removed &&
        focusInsideRef.current &&
        !dockRef.current?.contains(document.activeElement)
      ) {
        focusTargetRef.current = selectedId;
      }
      return;
    }
    const next = nextSelection(previousIds, nextIds, selectedId) ?? nextIds[0];
    setSelectedId(next);
    setLockedId(next);
    /* eslint-enable react-hooks/set-state-in-effect */
    if (lockTimer.current !== null) {
      window.clearTimeout(lockTimer.current);
    }
    lockTimer.current = window.setTimeout(() => {
      lockTimer.current = null;
      setLockedId(null);
    }, LOCK_MS);
    if (focusInsideRef.current) {
      focusTargetRef.current = next;
    }
  }, [draftsWaiting, selectedId]);

  useEffect(() => {
    return () => {
      if (lockTimer.current !== null) {
        window.clearTimeout(lockTimer.current);
      }
    };
  }, []);

  useEffect(() => {
    const target = focusTargetRef.current;
    if (!target || target !== activeId) {
      return;
    }
    focusTargetRef.current = null;
    const dock = dockRef.current;
    if (!dock) {
      return;
    }
    if (draftsWaiting.length <= 1) {
      dock.querySelector<HTMLTextAreaElement>("textarea")?.focus();
    } else {
      dock
        .querySelector<HTMLElement>('[role="tab"][aria-selected="true"]')
        ?.focus();
    }
  }, [draftsWaiting.length, activeId]);

  useEffect(() => {
    const selected = dockRef.current?.querySelector<HTMLElement>(
      '[role="tab"][aria-selected="true"]'
    );
    selected?.scrollIntoView?.({ block: "nearest", inline: "nearest" });
  }, [activeId, ids.length]);

  function selectTab(next: string) {
    if (lockTimer.current !== null) {
      window.clearTimeout(lockTimer.current);
      lockTimer.current = null;
    }
    setLockedId(null);
    setSelectedId(next);
  }

  function handleBlur(event: FocusEvent<HTMLDivElement>) {
    const next = event.relatedTarget;
    if (!(next instanceof Node) || !event.currentTarget.contains(next)) {
      focusInsideRef.current = false;
    }
  }

  if (draftsWaiting.length === 0) {
    return null;
  }

  const single = draftsWaiting.length === 1 ? draftsWaiting[0] : null;

  return (
    <div
      className="draft-dock"
      role="region"
      aria-label={t("chatView.draftsWaiting")}
      ref={dockRef}
      onFocusCapture={() => {
        focusInsideRef.current = true;
      }}
      onBlur={handleBlur}
    >
      <div className="draft-dock__box">
        {single ? (
          <div className="draft-dock__head draft-dock__head--single">
            <span className="tcard__icon">
              <ChatsCircle className="ic" aria-hidden="true" />
            </span>
            <span className="tcard__name">{draftName(single, t)}</span>
            <span className="tcard__ref" title={draftTitle(single)}>
              {draftTitle(single)}
            </span>
          </div>
        ) : (
          <div className="draft-dock__head draft-dock__head--tabs">
            <div className="draft-dock__tablist">
              <Tabs
                variant="panel"
                items={draftsWaiting.map((item) => ({
                  id: draftId(item),
                  label: draftTitle(item),
                  title: draftTitle(item),
                }))}
                value={activeId ?? ""}
                onChange={selectTab}
                label={t("chatView.draftsWaiting")}
                idPrefix="draft-tab"
              />
            </div>
            <span className="draft-dock__count">
              {t("draftDock.waiting", { n: draftsWaiting.length })}
            </span>
          </div>
        )}
        {draftsWaiting.map((item) => {
          const id = draftId(item);
          const selected = id === activeId;
          return (
            <div
              key={id}
              id={hasTabs ? `draft-panel-${id}` : undefined}
              className="draft-dock__panel"
              role={hasTabs ? "tabpanel" : undefined}
              aria-labelledby={hasTabs ? `draft-tab-${id}` : undefined}
              hidden={!selected}
            >
              <ChannelCard
                docked
                actionsDisabled={lockedId === id}
                item={item}
                currentSessionId={currentSessionId}
                connections={connections}
                runs={runs}
                onOpenRun={onOpenRun}
                onConfirmDraft={onConfirmDraft}
                onCancelDraft={onCancelDraft}
              />
            </div>
          );
        })}
      </div>
    </div>
  );
}
