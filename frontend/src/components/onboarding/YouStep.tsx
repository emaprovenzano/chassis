import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { fetchAppSettings, putAppSettings } from "@/services/ProjectsService";
import Button from "@/components/ui/button/Button";
import Spinner from "@/components/ui/spinner/Spinner";
import StepShell from "./StepShell";
import { LANGUAGES } from "@/libs/lang/languages";
import Select from "@/components/ui/select/Select";
import ThemeChoice from "@/components/ui/themeChoice/ThemeChoice";
import EditorPicker from "@/components/editors/editorPicker/EditorPicker";
import { useTheme } from "@/hooks/useTheme";

export interface YouData {
  language: string;
  name: string;
}

/** Step 2: language and theme (both applied at once) and name, kept in the user memory. */
export default function YouStep({
  value,
  onChange,
  onNext,
}: {
  value: YouData;
  onChange: (next: YouData) => void;
  onNext: () => void;
}) {
  const { t } = useTranslation("onboarding");
  const { theme, setTheme } = useTheme();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [editor, setEditor] = useState("");

  // A detected editor is proposed already selected; the memory's own one wins.
  useEffect(() => {
    let active = true;
    fetchAppSettings().then(
      (data) => {
        if (!active) {
          return;
        }
        setEditor(data.editor?.command || data.editors?.[0]?.command || "");
      },
      () => undefined
    );
    return () => {
      active = false;
    };
  }, []);

  /** Language, theme and name go to the settings, which also write them in the user memory. */
  async function save(withDetails: boolean) {
    setBusy(true);
    setError(null);
    try {
      const name = value.name.trim();
      await putAppSettings({
        language: value.language,
        theme,
        // In progress: a reload shows the onboarding again, even with a name and a connection.
        onboarded: false,
        ...(withDetails && name ? { user_name: name } : {}),
        ...(editor.trim() ? { editor: editor.trim() } : {}),
      });
      onNext();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : t("you.couldNotSave"));
    } finally {
      setBusy(false);
    }
  }

  return (
    <StepShell
      error={error}
      left={
        <Button variant="link" disabled={busy} onClick={() => void save(false)}>
          {t("skip")}
        </Button>
      }
      right={
        <Button
          variant="primary"
          disabled={busy}
          onClick={() => void save(true)}
        >
          {busy ? (
            <>
              <Spinner label={t("saving")} />
              {t("saving")}
            </>
          ) : (
            t("next")
          )}
        </Button>
      }
    >
      <div className="onb-head">
        <h2 className="onb-head__title">{t("you.title")}</h2>
        <p className="onb-head__text">{t("you.intro")}</p>
      </div>
      <div className="onb-field">
        <span className="onb-field__label">{t("you.language")}</span>
        <Select
          label={t("you.language")}
          value={value.language}
          options={LANGUAGES.map((item) => ({
            value: item.code,
            label: item.name,
          }))}
          onChange={(language) => onChange({ ...value, language })}
        />
        <span className="onb-field__hint">{t("you.languageHint")}</span>
      </div>
      <div className="onb-field">
        <span className="onb-field__label">{t("you.theme")}</span>
        <ThemeChoice
          label={t("you.theme")}
          value={theme}
          options={[
            { value: "light", label: t("you.light") },
            { value: "dark", label: t("you.dark") },
          ]}
          onChange={setTheme}
        />
      </div>
      <div className="onb-field">
        <span className="onb-field__label">{t("you.editor")}</span>
        <EditorPicker
          label={t("you.editor")}
          value={editor}
          onChange={setEditor}
        />
        <span className="onb-field__hint">{t("you.editorHint")}</span>
      </div>
      <label className="onb-field">
        <span className="onb-field__label">{t("you.name")}</span>
        <input
          className="padd__input"
          autoComplete="off"
          data-bwignore
          placeholder={t("you.namePlaceholder")}
          value={value.name}
          onChange={(event) => onChange({ ...value, name: event.target.value })}
        />
      </label>
    </StepShell>
  );
}
