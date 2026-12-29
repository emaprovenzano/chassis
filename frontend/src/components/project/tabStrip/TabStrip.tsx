import "./TabStrip.scss";
import {
  Fragment,
  useEffect,
  useRef,
  useState,
  type KeyboardEvent,
  type PointerEvent as ReactPointerEvent,
} from "react";
import {
  DotsThree,
  MagnifyingGlass,
  SquaresFour,
  X,
} from "@phosphor-icons/react";
import type { ProjectCard } from "@/globals/ts/types/ResInterfaces";
import { useTranslation } from "react-i18next";
import { openInNewWindow } from "@/services/RouteService";
import { cachedProjectName } from "@/services/ProjectNameService";
import ProjectSwitcher from "@/components/project/projectSwitcher/ProjectSwitcher";
import Menu, { MenuItem } from "@/components/ui/menu/Menu";
import type { Anchor } from "@/utils/PlaceMenuUtils";
import type { LiveCounts } from "@/hooks/useProjects";
import BrandMark from "@/components/ui/brandMark/BrandMark";
import Badge from "@/components/ui/badge/Badge";
import { finalIndex, insertionIndex, moveItem } from "@/utils/TabOrderUtils";

interface Props {
  open: string[];
  active: string | null;
  projects: ProjectCard[];
  live: Record<string, LiveCounts>;
  /** Unread "your turn" per project, as each frame counts it (opened sessions are read). */
  unread?: Record<string, number>;
  onSelect: (id: string | null) => void;
  onClose: (id: string) => void;
  /** The tabs in their new order (a drag, or Alt+←/→ on a focused tab). */
  onReorder: (open: string[]) => void;
  /** The search button at the right end (Ctrl+K): the shell asks the open project to show its palette. */
  onSearch?: () => void;
}

/** A pointer must move this far before a press on a tab becomes a drag. */
const DRAG_THRESHOLD_PX = 5;

interface Drag {
  id: string;
  from: number;
  startX: number;
  dx: number;
  insertion: number;
  centres: number[];
}

/** Home plus one tab per open project: name, badge colour and the "your turn" count. */
export default function TabStrip({
  open,
  active,
  projects,
  live,
  unread = {},
  onSelect,
  onClose,
  onReorder,
  onSearch,
}: Props) {
  const { t } = useTranslation("project");
  const [drag, setDrag] = useState<Drag | null>(null);
  const dragRef = useRef<Drag | null>(null);
  const tabs = useRef(new Map<string, HTMLElement>());
  const suppressClick = useRef(false);
  const focusAfter = useRef<string | null>(null);

  // After a keyboard move the tab stays focused, wherever React put it.
  useEffect(() => {
    if (focusAfter.current) {
      tabs.current
        .get(focusAfter.current)
        ?.querySelector<HTMLElement>(".tab__main")
        ?.focus();
      focusAfter.current = null;
    }
  }, [open]);

  function startDrag(event: ReactPointerEvent<HTMLElement>, id: string) {
    if (event.button !== 0 || open.length < 2) {
      return;
    }
    const startX = event.clientX;
    const from = open.indexOf(id);
    const centres = open.map((item) => {
      const box = tabs.current.get(item)?.getBoundingClientRect();
      return box ? box.left + box.width / 2 : 0;
    });
    function move(moveEvent: PointerEvent) {
      const dx = moveEvent.clientX - startX;
      if (!dragRef.current && Math.abs(dx) < DRAG_THRESHOLD_PX) {
        return;
      }
      const next: Drag = {
        id,
        from,
        startX,
        dx,
        centres,
        insertion: insertionIndex(centres, moveEvent.clientX),
      };
      dragRef.current = next;
      document.body.classList.add("is-dragging-tab");
      setDrag(next);
    }
    function end() {
      document.removeEventListener("pointermove", move);
      document.removeEventListener("pointerup", end);
      document.removeEventListener("pointercancel", end);
      document.body.classList.remove("is-dragging-tab");
      const done = dragRef.current;
      dragRef.current = null;
      setDrag(null);
      if (done) {
        // the click that ends a drag must not select the tab
        suppressClick.current = true;
        window.setTimeout(() => {
          suppressClick.current = false;
        }, 0);
        const to = finalIndex(done.from, done.insertion);
        if (to !== done.from) {
          onReorder(moveItem(open, done.from, to));
        }
      }
    }
    document.addEventListener("pointermove", move);
    document.addEventListener("pointerup", end);
    document.addEventListener("pointercancel", end);
  }

  function onTabKeyDown(event: KeyboardEvent<HTMLElement>, id: string) {
    if (
      !event.altKey ||
      (event.key !== "ArrowLeft" && event.key !== "ArrowRight")
    ) {
      return;
    }
    event.preventDefault();
    const from = open.indexOf(id);
    const to = from + (event.key === "ArrowLeft" ? -1 : 1);
    if (to < 0 || to >= open.length) {
      return;
    }
    onReorder(moveItem(open, from, to));
    focusAfter.current = id;
  }
  const [menu, setMenu] = useState<{
    id: string;
    trigger: HTMLButtonElement | null;
    anchor: Anchor;
  } | null>(null);

  return (
    <div
      className="tabstrip"
      role="tablist"
      aria-label={t("tabStrip.openProjects")}
    >
      <button
        type="button"
        role="tab"
        aria-selected={active === null}
        className={`tab tab--home${active === null ? " on" : ""}`}
        onClick={() => onSelect(null)}
      >
        <BrandMark />
        <span className="tab__name">{t("tabStrip.home")}</span>
      </button>
      {open.map((id, index) => {
        const project = projects.find((item) => item.id === id);
        // The frame knows what was read; without a frame the server count is the best we have.
        const waiting =
          unread[id] ?? live[id]?.needs_you ?? project?.needs_you ?? 0;
        return (
          <Fragment key={id}>
            {drag &&
              drag.insertion === index &&
              drag.insertion !== drag.from &&
              drag.insertion !== drag.from + 1 && (
                <span className="tab-drop" aria-hidden="true" />
              )}
            <div
              ref={(node) => {
                if (node) {
                  tabs.current.set(id, node);
                } else {
                  tabs.current.delete(id);
                }
              }}
              className={`tab${active === id ? " on" : ""}${project && !project.available ? " is-missing" : ""}${drag?.id === id ? " is-drag" : ""}`}
              style={
                drag?.id === id
                  ? { transform: `translateX(${drag.dx}px)` }
                  : undefined
              }
              onPointerDown={(event) => startDrag(event, id)}
              onMouseDown={(event) => {
                if (event.button === 1) {
                  event.preventDefault(); // no autoscroll cursor on a middle click
                }
              }}
              onAuxClick={(event) => {
                if (event.button === 1) {
                  event.preventDefault();
                  onClose(id);
                }
              }}
              onContextMenu={(event) => {
                event.preventDefault();
                setMenu({
                  id,
                  trigger: null,
                  anchor: {
                    left: event.clientX,
                    top: event.clientY,
                    right: event.clientX,
                    bottom: event.clientY,
                  },
                });
              }}
            >
              <button
                type="button"
                role="tab"
                aria-selected={active === id}
                className="tab__main"
                title={project?.path}
                onKeyDown={(event) => onTabKeyDown(event, id)}
                onClick={() => {
                  if (!suppressClick.current) {
                    onSelect(id);
                  }
                }}
              >
                <span
                  className="tab__dot"
                  style={{ background: project?.color ?? "var(--text-3)" }}
                  aria-hidden="true"
                />
                <span className="tab__name">
                  {project?.name ?? cachedProjectName(id) ?? ""}
                </span>
                {waiting > 0 && (
                  <Badge
                    variant="count"
                    aria-label={t("shared.needYou", { n: waiting })}
                  >
                    {waiting}
                  </Badge>
                )}
              </button>
              <button
                type="button"
                className="tab__btn"
                aria-label={t("tabStrip.tabMenu")}
                aria-haspopup="menu"
                onClick={(event) => {
                  if (menu?.id === id) {
                    setMenu(null);
                    return;
                  }
                  const box = event.currentTarget.getBoundingClientRect();
                  setMenu({
                    id,
                    trigger: event.currentTarget,
                    anchor: {
                      left: box.left,
                      top: box.top,
                      right: box.right,
                      bottom: box.bottom,
                    },
                  });
                }}
              >
                <DotsThree className="ic" aria-hidden="true" />
              </button>
              <button
                type="button"
                className="tab__btn"
                aria-label={t("shared.closeTab")}
                title={t("shared.closeTab")}
                onClick={() => onClose(id)}
              >
                <X className="ic" aria-hidden="true" />
              </button>
            </div>
          </Fragment>
        );
      })}
      {drag &&
        drag.insertion === open.length &&
        drag.from !== open.length - 1 && (
          <span className="tab-drop" aria-hidden="true" />
        )}
      {/* The project switcher lives here now that the desktop top bar is gone. */}
      <div className="tabstrip__spacer" />
      {onSearch && (
        <button
          type="button"
          className="tabstrip__app"
          aria-label={t("common:general.searchFilesMemoryChats")}
          title={`${t("common:general.searchFilesMemoryChats")} (Ctrl+K)`}
          onClick={onSearch}
        >
          <MagnifyingGlass className="ic" aria-hidden="true" />
        </button>
      )}
      <ProjectSwitcher current={active} projects={projects} live={live}>
        <SquaresFour className="ic" weight="fill" aria-hidden="true" />
        <span className="tab__name">{t("shared.projects")}</span>
      </ProjectSwitcher>
      {menu && (
        <Menu
          anchor={menu.anchor}
          trigger={menu.trigger}
          label={t("tabStrip.tabMenu")}
          onClose={() => setMenu(null)}
        >
          <MenuItem
            onClick={() => {
              openInNewWindow(menu.id);
              setMenu(null);
            }}
          >
            {t("shared.openInNewWindow")}
          </MenuItem>
          <MenuItem
            onClick={() => {
              onClose(menu.id);
              setMenu(null);
            }}
          >
            {t("shared.closeTab")}
          </MenuItem>
        </Menu>
      )}
    </div>
  );
}
