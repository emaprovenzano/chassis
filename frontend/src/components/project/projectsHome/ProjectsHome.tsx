import "./ProjectsHome.scss";
import { useCallback, useState } from "react";
import { DotsThree, Plus } from "@phosphor-icons/react";
import { locateProject, removeProject } from "@/services/ProjectsService";
import type { ProjectCard } from "@/globals/ts/types/ResInterfaces";
import { useTranslation } from "react-i18next";
import { relativeTime } from "@/utils/RelativeTimeUtils";
import AddProjectModal from "@/components/project/addProjectModal/AddProjectModal";
import FolderDialogButton from "@/components/project/folderPicker/FolderDialogButton";
import ConfirmDialog from "@/components/ui/confirmDialog/ConfirmDialog";
import Menu, { MenuItem } from "@/components/ui/menu/Menu";
import type { Anchor } from "@/utils/PlaceMenuUtils";
import { openInNewWindow, openProject } from "@/services/RouteService";
import { useProjects } from "@/hooks/useProjects";
import Banner from "@/components/ui/banner/Banner";
import EmptyState from "@/components/ui/emptyState/EmptyState";
import ListRow from "@/components/ui/listRow/ListRow";
import Skeleton from "@/components/ui/skeleton/Skeleton";
import Button from "@/components/ui/button/Button";
import IconButton from "@/components/ui/iconButton/IconButton";
import StatusText from "@/components/ui/statusText/StatusText";
import { errorText } from "@/services/ApiErrorService";

interface CardProps {
  project: ProjectCard;
  needsYou: number;
  running: number;
  onChanged: () => void;
  /** The page owns the menu, so opening one closes the other. */
  onMenu: (project: ProjectCard, trigger: HTMLButtonElement) => void;
  /** "Remove from chassis…": the page asks in a modal, never inline. */
  onRemove: (project: ProjectCard) => void;
}

function Card({
  project,
  needsYou,
  running,
  onChanged,
  onMenu,
  onRemove,
}: CardProps) {
  const { t } = useTranslation("project");
  const [locating, setLocating] = useState(false);
  const [path, setPath] = useState(project.path);
  const [error, setError] = useState<string | null>(null);

  async function run(action: () => Promise<unknown>) {
    setError(null);
    try {
      await action();
      setLocating(false);
      onChanged();
    } catch (cause) {
      setError(errorText(cause, t("projectsHome.couldNotChange")));
    }
  }

  if (!project.available) {
    return (
      <li className="pcard pcard--missing">
        <div className="pcard__missing-head">
          <span className="pcard__name">{project.name}</span>
          <span className="pcard__path">{project.path}</span>
        </div>
        <Banner
          variant="warn"
          action={
            locating ? undefined : (
              <>
                <Button size="sm" onClick={() => setLocating(true)}>
                  {t("projectsHome.locate")}
                </Button>
                <Button
                  variant="danger"
                  size="sm"
                  onClick={() => onRemove(project)}
                >
                  {t("common:general.remove")}
                </Button>
              </>
            )
          }
        >
          {project.refusal
            ? t(
                `projectsHome.refusal.${project.refusal.code}`,
                project.refusal.params ?? {}
              )
            : t("projectsHome.theFolderOrIts")}
        </Banner>
        {locating && (
          <div className="pcard__locate">
            <FolderDialogButton
              onPick={setPath}
              onError={(cause) =>
                setError(errorText(cause, t("projectsHome.couldNotChange")))
              }
            />
            <input
              className="padd__input mono"
              aria-label={t("projectsHome.newPath")}
              value={path}
              onChange={(event) => setPath(event.target.value)}
            />
            <Button
              variant="primary"
              size="sm"
              onClick={() =>
                void run(() => locateProject(project.id, path.trim()))
              }
            >
              {t("common:general.save")}
            </Button>
            <Button size="sm" onClick={() => setLocating(false)}>
              {t("common:general.cancel")}
            </Button>
          </div>
        )}
        {error && (
          <StatusText variant="form-error" role="alert">
            {error}
          </StatusText>
        )}
      </li>
    );
  }

  const states: { text: string; tone: string }[] = [];
  if (needsYou > 0) {
    states.push({ text: t("shared.needYou", { n: needsYou }), tone: "need" });
  }
  if (running > 0) {
    states.push({
      text: t("common:general.running", { n: running }),
      tone: "run",
    });
  }
  if (states.length === 0 && project.last_activity) {
    states.push({ text: relativeTime(project.last_activity), tone: "quiet" });
  }

  return (
    <li className="pcard pcard--row">
      <ListRow
        as="button"
        className="pcard__open"
        onClick={() => openProject(project.id)}
      >
        <span className="l1">
          <span className="t">{project.name}</span>
          {states.map((item) => (
            <span
              key={item.tone}
              className={`pcard__state pcard__state--${item.tone}`}
            >
              {item.text}
            </span>
          ))}
        </span>
        <span className="pcard__line">
          <span className="pcard__path">{project.path}</span>
          {project.dirty && (
            <span className="pcard__dirty">
              {t("projectsHome.uncommittedChanges")}
            </span>
          )}
        </span>
      </ListRow>
      <div className="pcard__more">
        <IconButton
          aria-label={t("projectsHome.projectMenu")}
          aria-haspopup="menu"
          onClick={(event) => {
            onMenu(project, event.currentTarget);
          }}
        >
          <DotsThree className="ic" weight="bold" aria-hidden="true" />
        </IconButton>
      </div>
      {error && (
        <div className="pcard__below">
          <StatusText variant="form-error" role="alert">
            {error}
          </StatusText>
        </div>
      )}
    </li>
  );
}

/** `/`: every project as a card; `/add` (the route) opens the add form too. */
export default function ProjectsHome({
  addOpen = false,
}: { addOpen?: boolean } = {}) {
  const { t } = useTranslation("project");
  const { projects, live, loading, refresh } = useProjects();
  const [adding, setAdding] = useState(addOpen);
  const [menu, setMenu] = useState<{
    project: ProjectCard;
    trigger: HTMLButtonElement;
    anchor: Anchor;
  } | null>(null);
  const [removing, setRemoving] = useState<ProjectCard | null>(null);
  const [error, setError] = useState<string | null>(null);
  const closeAdd = useCallback(() => setAdding(false), []);

  async function remove(project: ProjectCard) {
    setError(null);
    try {
      await removeProject(project.id);
      // A tab of this project, if open, goes with it.
      window.dispatchEvent(
        new CustomEvent("chassis:project-removed", { detail: project.id })
      );
      setRemoving(null);
      refresh();
    } catch (cause) {
      setError(errorText(cause, t("projectsHome.couldNotRemove")));
    }
  }

  return (
    <main className="phome">
      <header className="phome__head">
        <h1>{t("shared.projects")}</h1>
        <Button variant="primary" onClick={() => setAdding(true)}>
          <Plus className="ic" aria-hidden="true" /> {t("shared.addProject")}
        </Button>
      </header>
      {adding && <AddProjectModal onAdded={refresh} onClose={closeAdd} />}
      {loading && <Skeleton label={t("common:general.loading")} rows={3} />}
      {!loading && projects.length === 0 && !adding && (
        <EmptyState>{t("projectsHome.noProjectsYetRun")}</EmptyState>
      )}
      <ul className="phome__grid">
        {projects.map((project) => (
          <Card
            key={project.id}
            project={project}
            needsYou={live[project.id]?.needs_you ?? project.needs_you ?? 0}
            running={live[project.id]?.running ?? project.running ?? 0}
            onChanged={refresh}
            onMenu={(target, trigger) => {
              const rect = trigger.getBoundingClientRect();
              setMenu({
                project: target,
                trigger,
                anchor: {
                  left: rect.left,
                  top: rect.top,
                  right: rect.right,
                  bottom: rect.bottom,
                },
              });
            }}
            onRemove={setRemoving}
          />
        ))}
      </ul>
      {menu && (
        <Menu
          anchor={menu.anchor}
          trigger={menu.trigger}
          label={t("projectsHome.projectMenu")}
          onClose={() => setMenu(null)}
        >
          <MenuItem
            onClick={() => {
              openInNewWindow(menu.project.id);
              setMenu(null);
            }}
          >
            {t("shared.openInNewWindow")}
          </MenuItem>
          <MenuItem
            danger
            onClick={() => {
              setRemoving(menu.project);
              setMenu(null);
            }}
          >
            {t("projectsHome.removeFromChassis")}
          </MenuItem>
        </Menu>
      )}
      {removing && (
        <ConfirmDialog
          title={t("projectsHome.removeFromChassis2", { name: removing.name })}
          body={t("projectsHome.thisOnlyRemovesThe")}
          confirmLabel={t("common:general.remove")}
          danger
          onConfirm={() => void remove(removing)}
          onCancel={() => setRemoving(null)}
        />
      )}
      {error && (
        <StatusText variant="form-error" role="alert">
          {error}
        </StatusText>
      )}
    </main>
  );
}
