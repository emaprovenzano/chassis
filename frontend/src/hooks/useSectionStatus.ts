import { useCallback, useState } from "react";
import { useTranslation } from "react-i18next";

/**
 * The save state every Settings section shares: whether it is saving, whether the last save
 * worked, and the one-line note in the footer ("Saved", an error).
 */
export function useSectionStatus() {
  const { t } = useTranslation("common");
  const [note, setNote] = useState<string | null>(null);
  const [noteError, setNoteError] = useState(false);
  const [saved, setSaved] = useState(false);
  const [saving, setSaving] = useState(false);

  const showNote = useCallback((text: string | null, failed = false) => {
    setNote(text);
    setNoteError(failed);
  }, []);

  /**
   * Runs one save. The task returns `false` to stop without saying "Saved" (it showed its own
   * note); a thrown error becomes the footer note.
   */
  async function save(
    task: () => Promise<boolean | void>,
    failure: string
  ): Promise<void> {
    setSaving(true);
    showNote(null);
    try {
      if ((await task()) === false) {
        return;
      }
      setSaved(true);
      showNote(t("general.saved"));
    } catch (cause) {
      showNote(
        cause instanceof Error && cause.message ? cause.message : failure,
        true
      );
    } finally {
      setSaving(false);
    }
  }

  return { note, noteError, saved, setSaved, saving, showNote, save };
}

export type SectionStatus = ReturnType<typeof useSectionStatus>;
