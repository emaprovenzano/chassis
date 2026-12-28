import "./ProjectSwitcher.scss";
import { useMemo, useRef, useState, type ReactNode } from "react";
import { CaretDown, Plus, SquaresFour } from "@phosphor-icons/react";
import type { ProjectCard } from "@/globals/ts/types/ResInterfaces";
import { useTranslation } from "react-i18next";
import { X } from "@phosphor-icons/react";
import { isEmbedded, openProject, tellShell } from "@/services/RouteService";
import Menu, { MenuItem, MenuSeparator } from "@/components/ui/menu/Menu";
import type { Anchor } from "@/utils/PlaceMenuUtils";
import { useShellTabs } from "@/hooks/useShellTabs";
import type { LiveCounts } from "@/hooks/useProjects";
import Badge from "@/components/ui/badge/Badge";
import IconButton from "@/components/ui/iconButton/IconButton";

export interface ProjectSwitcherProps {
  /** Id of the project this tab shows, null on the home. */
  current: string | null;
  projects: ProjectCard[];
  live: Record<string, LiveCounts>;
  children: ReactNode;
}

function waiting(
  project: ProjectCard,
  live: Record<string, LiveCounts>
): number {
  return live[project.id]?.needs_you ?? project.needs_you ?? 0;
}

/** The "chassis" brand as a menu: search, projects with their "your turn" badge, all, add. */
export default function ProjectSwitcher({
  current,
  projects,
  live,
  children,
}: ProjectSwitcherProps) {
  const { t } = useTranslation("project");
  const [open, setOpen] = useState(false);
  const [anchor, setAnchor] = useState<Anchor | null>(null);
  const [trigger, setTrigger] = useState<HTMLButtonElement | null>(null);
  const [query, setQuery] = useState("");
  const triggerRef = useRef<HTMLButtonElement>(null);
  const tabs = useShellTabs();

  function toggle() {
    if (open) {
      setOpen(false);
      return;
    }
    const element = triggerRef.current;
    const box = element?.getBoundingClientRect();
    setTrigger(element);
    setAnchor(
      box
        ? { left: box.left, top: box.top, right: box.right, bottom: box.bottom }
        : null
    );
    setOpen(true);
  }

  const shown = useMemo(() => {
    const needle = query.trim().toLowerCase();
    return projects.filter(
      (project) =>
        !needle ||
        project.name.toLowerCase().includes(needle) ||
        project.path.toLowerCase().includes(needle)
    );
  }, [projects, query]);
  const others = projects.filter((project) => project.id !== current);
  const others_waiting = others.reduce(
    (sum, project) => sum + waiting(project, live),
    0
  );

  function choose(id: string | null, add = false) {
    setOpen(false);
    setQuery("");
    if (add) {
      openProject(null, "/add");
      return;
    }
    openProject(id);
  }

  return (
    <div className="switcher">
      <button
        ref={triggerRef}
        type="button"
        className="switcher__trigger"
        aria-haspopup="menu"
        aria-expanded={open}
        title={t("projectSwitcher.switchProject")}
        onClick={toggle}
      >
        {children}
        <CaretDown className="ic switcher__caret" aria-hidden="true" />
        {others_waiting > 0 && (
          <span
            className="switcher__dot"
            aria-label={t("projectSwitcher.waitingInOtherProjects", {
              n: others_waiting,
            })}
          >
            {others_waiting}
          </span>
        )}
      </button>
      {open && anchor && (
        <Menu
          anchor={anchor}
          trigger={trigger}
          label={t("shared.projects")}
          scroll="body"
          focusFirst={false}
          onClose={() => setOpen(false)}
        >
          <input
            className="menu__search"
            type="search"
            placeholder={t("projectSwitcher.searchProjects")}
            aria-label={t("projectSwitcher.searchProjects")}
            value={query}
            autoFocus
            onChange={(event) => setQuery(event.target.value)}
          />
          <ul className="menu__list">
            {[...shown]
              .sort(
                (x, y) =>
                  Number(tabs.open.includes(y.id)) -
                  Number(tabs.open.includes(x.id))
              )
              .map((project) => {
                const count = waiting(project, live);
                const isOpen = tabs.open.includes(project.id);
                return (
                  <li key={project.id} className="switcher__row">
                    <MenuItem
                      current={project.id === current}
                      disabled={!project.available}
                      title={
                        project.available
                          ? project.path
                          : t("projectSwitcher.folderNotFound", {
                              path: project.path,
                            })
                      }
                      onClick={() => choose(project.id)}
                      end={
                        <>
                          {count > 0 && (
                            <Badge
                              variant="count"
                              aria-label={t("shared.needYou", { n: count })}
                            >
                              {count}
                            </Badge>
                          )}
                          {!project.available && (
                            <span className="switcher__note">
                              {t("projectSwitcher.missing")}
                            </span>
                          )}
                        </>
                      }
                    >
                      {project.name}
                    </MenuItem>
                    {isOpen && isEmbedded() && (
                      <IconButton
                        className="switcher__close"
                        aria-label={t("shared.closeTab")}
                        title={t("shared.closeTab")}
                        onClick={() =>
                          tellShell({
                            chassis: true,
                            t: "close",
                            id: project.id,
                          })
                        }
                      >
                        <X className="ic" aria-hidden="true" />
                      </IconButton>
                    )}
                  </li>
                );
              })}
            {shown.length === 0 && (
              <li className="menu__empty">
                {t("projectSwitcher.noProjectFound")}
              </li>
            )}
          </ul>
          <MenuSeparator />
          <MenuItem
            icon={<SquaresFour className="ic" aria-hidden="true" />}
            onClick={() => choose(null)}
          >
            {t("projectSwitcher.allProjects")}
          </MenuItem>
          <MenuItem
            icon={<Plus className="ic" aria-hidden="true" />}
            onClick={() => choose(null, true)}
          >
            {t("shared.addProject")}
          </MenuItem>
        </Menu>
      )}
    </div>
  );
}
