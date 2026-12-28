import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { setLanguage } from "@/libs/lang/i18n";
import { LANGUAGES } from "@/libs/lang/languages";
import type { Theme } from "@/hooks/useTheme";
import Card from "@/components/ui/card/Card";
import ThemeChoice from "@/components/ui/themeChoice/ThemeChoice";
import Field from "@/components/ui/field/Field";
import Select from "@/components/ui/select/Select";
import { fetchAppSettings } from "@/services/ProjectsService";
import {
  announceAppSettings,
  saveAppSetting,
} from "@/services/AppSettingsService";
import { getEditors } from "@/services/SettingsService";
import EditorPicker from "@/components/editors/editorPicker/EditorPicker";
import { showErrorToast } from "@/utils/feedback/ToastUtils";
import SettingsSectionFrame from "@/components/settings/settingsSectionFrame/SettingsSectionFrame";
import { useSectionStatus } from "@/hooks/useSectionStatus";

interface GeneralSectionProps {
  theme: Theme;
  /** Called on Save only: the theme never applies before it. */
  onSetTheme?: (next: Theme) => void;
  userName: string;
  onUserName?: (name: string) => void;
}

/** Your name, the language and the theme; nothing applies before Save. */
export default function GeneralSection({
  theme,
  onSetTheme,
  userName,
  onUserName,
}: GeneralSectionProps) {
  const { t, i18n } = useTranslation("settings");
  const lang = i18n.language;
  const status = useSectionStatus();
  const [nameDraft, setNameDraft] = useState<string | null>(null);
  const [langDraft, setLangDraft] = useState<string | null>(null);
  const [themeDraft, setThemeDraft] = useState<Theme | null>(null);
  const [editorDraft, setEditorDraft] = useState<string | null>(null);
  const [editorSaved, setEditorSaved] = useState<string | null>(null);
  /** The editors the machine had when the section opened; `null` until read. */
  const [installed, setInstalled] = useState<string[] | null>(null);

  // The editor command is read here, not passed down from the shell: it changes only here.
  useEffect(() => {
    let active = true;
    fetchAppSettings().then(
      (data) => {
        if (!active) {
          return;
        }
        setEditorSaved(data.editor?.command ?? "");
        // The default came from another machine and this one does not have it.
        if (data.editor?.command && !data.editor.resolved) {
          showErrorToast(t("generalSection.editorMissing"));
        }
      },
      () => undefined
    );
    // Detected now, not the copy the app settings carry.
    getEditors().then(
      (editors) => active && setInstalled(editors.map((item) => item.command)),
      () => undefined
    );
    return () => {
      active = false;
    };
  }, [t]);

  /** The chosen command: the stored or drafted one. */
  const editorValue = editorDraft ?? editorSaved ?? "";
  // Only the editor saved in the user memory can be missing here; none while choosing.
  const missing =
    installed !== null &&
    editorDraft === null &&
    Boolean(editorSaved) &&
    !installed.includes(editorSaved ?? "");

  function saveGeneral() {
    if (status.saving) {
      return;
    }
    void status.save(async () => {
      // One save, so the user memory gets one commit for what changed.
      const patch: Parameters<typeof saveAppSetting>[0] = {};
      const name = (nameDraft ?? userName).trim();
      if (name && name !== userName) {
        onUserName?.(name);
        patch.user_name = name;
      }
      if (langDraft && langDraft !== lang) {
        void setLanguage(langDraft);
        patch.language = langDraft;
      }
      if (themeDraft && themeDraft !== theme) {
        onSetTheme?.(themeDraft);
        patch.theme = themeDraft;
      }
      const editor = (editorDraft ?? editorSaved ?? "").trim();
      if (editorDraft !== null && editor !== (editorSaved ?? "")) {
        patch.editor = editor;
      }
      if (Object.keys(patch).length) {
        saveAppSetting(patch);
        announceAppSettings();
      }
      setNameDraft(null);
      setLangDraft(null);
      setThemeDraft(null);
      setEditorSaved(editor);
      setEditorDraft(null);
    }, t("shared.couldNotSave"));
  }

  const dirty =
    (nameDraft !== null && nameDraft.trim() !== userName) ||
    (langDraft !== null && langDraft !== lang) ||
    (themeDraft !== null && themeDraft !== theme) ||
    (editorDraft !== null && editorDraft.trim() !== (editorSaved ?? ""));

  function cancel() {
    setNameDraft(null);
    setLangDraft(null);
    setThemeDraft(null);
    setEditorDraft(null);
  }

  return (
    <SettingsSectionFrame
      status={status}
      save={{ onSave: saveGeneral, onCancel: cancel, disabled: !dirty }}
    >
      <Card title={t("generalSection.you")}>
        <div className="card__grid">
          <Field label={t("generalSection.yourName")} stack>
            <input
              className="padd__input"
              aria-label={t("generalSection.yourName")}
              autoComplete="off"
              data-bwignore
              value={nameDraft ?? userName}
              onChange={(event) => setNameDraft(event.target.value)}
            />
          </Field>
          <Field label={t("common:general.language")} stack>
            <Select
              label={t("common:general.language")}
              value={langDraft ?? lang}
              options={LANGUAGES.map((item) => ({
                value: item.code,
                label: item.name,
              }))}
              onChange={setLangDraft}
            />
          </Field>
        </div>
        <p className="card__note">
          {t("generalSection.changingTheLanguageDoes")}
        </p>
      </Card>
      <Card title={t("generalSection.theme")}>
        <ThemeChoice
          label={t("generalSection.theme")}
          value={themeDraft ?? theme}
          options={[
            { value: "light", label: t("generalSection.light") },
            { value: "dark", label: t("generalSection.dark") },
          ]}
          onChange={setThemeDraft}
        />
        <p className="card__note">{t("generalSection.themeHint")}</p>
      </Card>
      <Card title={t("generalSection.editor")}>
        <Field
          label={t("generalSection.editorField")}
          error={
            missing
              ? t("generalSection.editorNotInstalled", { name: editorValue })
              : undefined
          }
        >
          <EditorPicker
            label={t("generalSection.editorField")}
            value={editorValue}
            onChange={setEditorDraft}
          />
        </Field>
        <p className="card__note">{t("generalSection.editorHint")}</p>
      </Card>
    </SettingsSectionFrame>
  );
}
