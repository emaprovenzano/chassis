import { useEffect, useRef, useState, type CSSProperties } from "react";
import { visibleText } from "@/utils/AcpContentUtils";
import type {
  BackupStatus,
  ProjectInfo,
  Settings,
  TrustItem,
} from "@/globals/ts/types/ResInterfaces";
import { importMemory } from "@/services/ProjectsService";
import { fetchTrustItems, trustProject } from "@/services/ProjectsService";
import {
  announceProjectSettings,
  putProjectSettings,
  putSettings,
} from "@/services/SettingsService";
import { useTranslation } from "react-i18next";
import { Plus, Trash } from "@phosphor-icons/react";
import { DEFAULT_CONNECTION_COLORS } from "@/contexts/ConnectionColorsContext";
import Badge from "@/components/ui/badge/Badge";
import Card from "@/components/ui/card/Card";
import EmptyState from "@/components/ui/emptyState/EmptyState";
import InfoRows from "@/components/ui/infoRows/InfoRows";
import "./ProjectSection.scss";
import ColorField from "@/components/ui/colorField/ColorField";
import { isHexColor } from "@/utils/ColorUtils";
import Field from "@/components/ui/field/Field";
import EditorPicker from "@/components/editors/editorPicker/EditorPicker";
import IconButton from "@/components/ui/iconButton/IconButton";
import StatusText from "@/components/ui/statusText/StatusText";
import SettingsSectionFrame from "@/components/settings/settingsSectionFrame/SettingsSectionFrame";
import { useSectionStatus } from "@/hooks/useSectionStatus";
import type { ProjectSectionData } from "@/hooks/useProjectSectionData";
import Button from "@/components/ui/button/Button";
import ConfirmDialog from "@/components/ui/confirmDialog/ConfirmDialog";
import Spinner from "@/components/ui/spinner/Spinner";
import Switch from "@/components/ui/switch/Switch";
import ImportMemory from "@/components/memory/importMemory/ImportMemory";
import { currentProjectId } from "@/services/RouteService";
import { bodyOf, errorText, statusOf } from "@/services/ApiErrorService";
import { showErrorToast, showSuccessToast } from "@/utils/feedback/ToastUtils";

const DEFAULT_PROJECT_COLOR = "#8f94ab";

/** One folder of the project and its editor, as edited here. */
interface EditorRowDraft {
  /** The line's own id: removing a row must not move the drafts of the others. */
  id: number;
  path: string;
  editor: string;
}

/** A refused save: the message, and the row it is about when the server named it. */
interface RowsError {
  path: string | null;
  text: string;
}

/** A row's path as the server stores it, to tie a refused row back to its line. */
function pathKey(value: string): string {
  const text = value
    .trim()
    .replace(/\\/g, "/")
    .replace(/^\/+|\/+$/g, "");
  return text === "" || text === "." ? "." : text;
}

/** The preset colours of a project badge; any other colour goes through the custom field. */
const PROJECT_COLOR_PRESETS = [
  { id: "amber", hex: "#f2b04c" },
  { id: "green", hex: "#8fd19e" },
  { id: "sky", hex: "#7fb6e8" },
  { id: "violet", hex: "#b89af0" },
  { id: "pink", hex: "#f08fb5" },
  { id: "gray", hex: "#9a9a9a" },
] as const;

interface ProjectSectionProps {
  /** What Settings read when it opened, before this section was chosen. */
  data: ProjectSectionData | null;
  settings: Settings | null;
  onSaved: (next: Settings) => void;
  /** The project's own look changed: the shell re-reads the project list at once. */
  onAppearanceSaved?: () => void;
  projectName?: string;
}

/** This project's own settings: the colour of its badge. */
export default function ProjectSection({
  data,
  settings,
  onSaved,
  onAppearanceSaved,
  projectName = "",
}: ProjectSectionProps) {
  const { t } = useTranslation("settings");
  const status = useSectionStatus();
  // The id the next row gets: a line keeps its own key when another one is removed.
  // It starts after the rows that come with the data, whose ids are 1..n.
  const nextRowId = useRef((data?.editors.length ?? 0) + 1);
  /** Rows and savedRows start from the same ids, or the section would read as dirty at once. */
  const [initialRows] = useState<EditorRowDraft[] | null>(() =>
    data ? data.editors.map((row, index) => ({ id: index + 1, ...row })) : null
  );
  const [projectColor, setProjectColor] = useState<string | null>(null);
  const [info, setInfo] = useState<ProjectInfo | null>(data?.info ?? null);
  const [memory, setMemory] = useState("");
  const [backupStatus, setBackupStatus] = useState<BackupStatus | null>(
    data?.backupStatus ?? null
  );
  const [confirming, setConfirming] = useState(false);
  const [importing, setImporting] = useState(false);
  // Trusted/Restricted: the dialog lists what trusting would cover first.
  const [trusting, setTrusting] = useState<TrustItem[] | null>(null);
  const [trustDraft, setTrustDraft] = useState<boolean | null>(null);
  // This project's editor rows on this machine: registry, never the memory.
  const [rows, setRows] = useState<EditorRowDraft[] | null>(initialRows);
  const [savedRows, setSavedRows] = useState<EditorRowDraft[]>(
    initialRows ?? []
  );
  const [rowsError, setRowsError] = useState<RowsError | null>(null);
  const projectId = currentProjectId();
  const colors =
    settings?.appearance?.connection_colors ?? DEFAULT_CONNECTION_COLORS;
  const saved = settings?.appearance?.project_color ?? DEFAULT_PROJECT_COLOR;

  // A very fast click can show the section before its data arrived: fill it once, then
  // Everything after the load is the section's own state.
  /* eslint-disable react-hooks/set-state-in-effect -- the data arrives once from the parent */
  useEffect(() => {
    if (!data || rows !== null) {
      return;
    }
    setInfo(data.info);
    setBackupStatus(data.backupStatus);
    const loaded = data.editors.map((row) => ({
      id: nextRowId.current++,
      ...row,
    }));
    setRows(loaded);
    setSavedRows(loaded);
  }, [data, rows]);
  /* eslint-enable react-hooks/set-state-in-effect */

  const canImport = Boolean(
    backupStatus && (backupStatus.backup || backupStatus.restorable.length)
  );

  /** Import the chosen memory: ask first when this project already has content. */
  async function runImport(confirm: boolean) {
    if (!projectId || !memory) {
      return;
    }
    setImporting(true);
    try {
      await importMemory(projectId, memory, confirm);
      showSuccessToast(t("projectSection.memoryImported"));
      setMemory("");
      setConfirming(false);
    } catch (cause) {
      if (statusOf(cause) === 409) {
        setConfirming(true);
        return;
      }
      showErrorToast(errorText(cause, t("projectSection.couldNotImport")));
    } finally {
      setImporting(false);
    }
  }

  function saveProject() {
    if (status.saving) {
      return;
    }
    void status.save(async () => {
      if (projectColor !== null && !isHexColor(projectColor)) {
        status.showNote(t("common:general.aColourIsRrggbb"), true);
        return false;
      }
      // Before the rest: onAppearanceSaved, below, also moves the shell's Restricted banner.
      if (trustDirty && projectId) {
        try {
          const card = await trustProject(projectId, trustShown);
          setInfo((current) =>
            current
              ? { ...current, trusted: card.trusted ?? trustShown }
              : current
          );
          setTrustDraft(null);
          announceProjectSettings();
        } catch (cause) {
          status.showNote(
            errorText(cause, t("projectSection.couldNotSaveSettings")),
            true
          );
          return false;
        }
      }
      const next = await putSettings({
        appearance: {
          connection_colors: colors,
          ...(projectColor ? { project_color: projectColor } : {}),
        },
      });
      onSaved(next);
      // The tab strip and the project list read the colour from GET /api/projects: re-read it
      // now instead of waiting for the shell's slow poll.
      onAppearanceSaved?.();
      setProjectColor(null);
      if (rows !== null && rowsDirty) {
        try {
          const saved = await putProjectSettings({
            editors: rows.map((row) => ({
              path: row.path.trim() || ".",
              editor: row.editor,
            })),
          });
          const stored = (saved.editors ?? []).map((row) => ({
            id: nextRowId.current++,
            ...row,
          }));
          setRows(stored);
          setSavedRows(stored);
          setRowsError(null);
          announceProjectSettings();
        } catch (cause) {
          setRowsError({
            path:
              bodyOf<{ detail?: { params?: { path?: string } } }>(cause)?.detail
                ?.params?.path ?? null,
            text: errorText(cause, t("projectSection.couldNotSaveSettings")),
          });
          return false;
        }
      }
    }, t("projectSection.couldNotSaveSettings"));
  }

  const current =
    projectColor ??
    settings?.appearance?.project_color ??
    DEFAULT_PROJECT_COLOR;
  const rowsDirty =
    rows !== null && JSON.stringify(rows) !== JSON.stringify(savedRows);
  const trusted = info?.trusted === true;
  const trustShown = trustDraft ?? trusted;
  const trustDirty = trustShown !== trusted;
  const dirty =
    (projectColor !== null && projectColor !== saved) ||
    rowsDirty ||
    trustDirty;

  /** Drops the drafts: the section shows what is saved again. */
  function cancelDrafts() {
    setProjectColor(null);
    setTrustDraft(null);
    setRows(savedRows);
    setRowsError(null);
  }

  async function openTrust() {
    if (!projectId) {
      return;
    }
    try {
      setTrusting(await fetchTrustItems(projectId));
    } catch (cause) {
      showErrorToast(
        errorText(cause, t("projectSection.couldNotSaveSettings"))
      );
    }
  }

  /** Save: trusting shows what it covers first, and saves only when confirmed. */
  function requestSave() {
    if (trustDirty && trustShown) {
      void openTrust();
    } else {
      saveProject();
    }
  }

  // A very fast click: the project's data is not here yet, so the section is not drawn empty.
  if (rows === null) {
    return (
      <SettingsSectionFrame
        status={status}
        save={{ onSave: requestSave, onCancel: cancelDrafts, disabled: !dirty }}
      >
        <EmptyState tone="loading">{t("projectSection.loading")}</EmptyState>
      </SettingsSectionFrame>
    );
  }

  return (
    <SettingsSectionFrame
      status={status}
      save={{
        onSave: requestSave,
        onCancel: cancelDrafts,
        disabled: !dirty,
      }}
    >
      <Card flush title={t("projectSection.trustTitle")}>
        <div className="project-trust">
          <Switch
            checked={trustShown}
            label={t("projectSection.trust")}
            onChange={(next) => {
              setTrustDraft(next);
              status.setSaved(false);
            }}
          />
        </div>
      </Card>
      <Card
        title={t("projectSection.colorTitle")}
        hint={t("projectSection.colorHint")}
      >
        <div className="project-swatches">
          <div
            className="project-swatches__row"
            role="radiogroup"
            aria-label={t("projectSection.colorTitle")}
          >
            {PROJECT_COLOR_PRESETS.map((preset) => (
              <button
                key={preset.id}
                type="button"
                role="radio"
                aria-checked={current.toLowerCase() === preset.hex}
                aria-label={t(`projectSection.preset.${preset.id}`)}
                title={t(`projectSection.preset.${preset.id}`)}
                className="project-swatches__dot"
                style={{ "--c": preset.hex } as CSSProperties}
                onClick={() => {
                  setProjectColor(preset.hex);
                  status.setSaved(false);
                }}
              />
            ))}
          </div>
          <span className="project-swatches__preview">
            {t("projectSection.preview")}
            <Badge color={isHexColor(current) ? current : saved}>
              {projectName}
            </Badge>
          </span>
        </div>
        <Field label={t("projectSection.custom")} stack>
          <ColorField
            value={current}
            onChange={(next) => {
              setProjectColor(next);
              status.setSaved(false);
            }}
            label={t("projectSection.projectBadgeColor")}
            fallback={DEFAULT_PROJECT_COLOR}
          />
        </Field>
      </Card>
      <Card
        title={t("projectSection.editorTitle")}
        action={
          <Button
            size="sm"
            onClick={() =>
              setRows((current) => [
                ...(current ?? []),
                {
                  id: nextRowId.current++,
                  path: "",
                  editor: current?.[0]?.editor ?? "",
                },
              ])
            }
          >
            <Plus className="ic" aria-hidden="true" />
            {t("projectSection.addEditor")}
          </Button>
        }
      >
        <div className="project-editors">
          {/* The column labels, once and above the grid. */}
          <span className="field__label">{t("projectSection.editorPath")}</span>
          <span className="field__label">
            {t("projectSection.editorColumn")}
          </span>
          <span aria-hidden="true" />
          {(rows ?? []).map((row) => {
            const shown =
              row.path === "." ? "" : row.path.replace(/^\.\/+/, "");
            const error =
              rowsError?.path && pathKey(rowsError.path) === pathKey(row.path)
                ? rowsError.text
                : null;
            const removable = (rows ?? []).length > 1;
            return (
              <div className="project-editors__row" key={row.id}>
                <div className="project-editors__path">
                  {/* A fixed adornment, not part of the value: empty is the root. */}
                  <span
                    className="project-editors__slash mono"
                    aria-hidden="true"
                  >
                    /
                  </span>
                  <input
                    className="padd__input mono project-editors__input"
                    aria-label={t("projectSection.editorPath")}
                    autoComplete="off"
                    data-bwignore
                    value={shown}
                    onChange={(event) => {
                      const path = event.target.value.trim() || ".";
                      setRows((current) =>
                        (current ?? []).map((item) =>
                          item.id === row.id ? { ...item, path } : item
                        )
                      );
                    }}
                  />
                </div>
                <EditorPicker
                  label={t("projectSection.editorFor", {
                    path: shown ? `/${shown}` : "/",
                  })}
                  value={row.editor}
                  onChange={(command) =>
                    setRows((current) =>
                      (current ?? []).map((item) =>
                        item.id === row.id ? { ...item, editor: command } : item
                      )
                    )
                  }
                />
                <IconButton
                  className={`project-editors__remove${removable ? "" : " project-editors__remove--hidden"}`}
                  aria-hidden={removable ? undefined : true}
                  tabIndex={removable ? undefined : -1}
                  aria-label={t("projectSection.removeRow")}
                  title={t("projectSection.removeRow")}
                  onClick={() =>
                    setRows((current) =>
                      (current ?? []).filter((item) => item.id !== row.id)
                    )
                  }
                >
                  <Trash className="ic" aria-hidden="true" />
                </IconButton>
                {error && (
                  <StatusText
                    variant="form-error"
                    role="alert"
                    className="project-editors__error"
                  >
                    {error}
                  </StatusText>
                )}
              </div>
            );
          })}
        </div>
        {rowsError && !rowsError.path && (
          <StatusText variant="form-error" role="alert">
            {rowsError.text}
          </StatusText>
        )}
      </Card>
      <Card flush title={t("projectSection.whereItLives")}>
        <InfoRows
          rows={[
            {
              label: t("projectSection.folder"),
              value: info?.root ?? "…",
              mono: true,
            },
            {
              label: t("projectSection.memoryAndContext"),
              value: info?.meta_dir ?? "…",
              mono: true,
            },
          ]}
        />
      </Card>
      {canImport && (
        <Card
          title={t("projectSection.memoryTitle")}
          hint={t("projectSection.memoryHint")}
          action={
            <Button
              size="sm"
              disabled={!memory || importing}
              onClick={() => void runImport(false)}
            >
              {importing ? (
                <>
                  <Spinner label={t("projectSection.importing")} />
                  {t("projectSection.importing")}
                </>
              ) : (
                t("projectSection.import")
              )}
            </Button>
          }
        >
          <ImportMemory
            value={memory}
            onChange={setMemory}
            disabled={importing}
            status={backupStatus ?? undefined}
          />
        </Card>
      )}
      {confirming && (
        <ConfirmDialog
          title={t("projectSection.replaceTitle")}
          body={t("projectSection.replaceBody")}
          confirmLabel={t("projectSection.replace")}
          danger
          onConfirm={() => void runImport(true)}
          onCancel={() => setConfirming(false)}
        />
      )}
      {trusting !== null && (
        <ConfirmDialog
          title={t("projectSection.trustTitle")}
          body={
            <>
              <p>{t("projectSection.trustWorkers")}</p>
              <ul className="project-trust__list">
                {trusting.length === 0 ? (
                  <li>{t("projectSection.trustEmpty")}</li>
                ) : (
                  trusting.map((item) => (
                    <li
                      key={
                        item.kind === "file"
                          ? item.path
                          : `${item.repo}:${item.cmd}`
                      }
                    >
                      <code className="mono">
                        {visibleText(
                          item.kind === "file"
                            ? item.path
                            : `${item.repo}: ${item.cmd}`
                        )}
                      </code>
                    </li>
                  ))
                )}
              </ul>
            </>
          }
          confirmLabel={t("projectSection.trustConfirm")}
          onConfirm={() => {
            setTrusting(null);
            saveProject();
          }}
          onCancel={() => setTrusting(null)}
        />
      )}
    </SettingsSectionFrame>
  );
}
