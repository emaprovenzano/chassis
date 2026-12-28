import { useTranslation } from "react-i18next";
import {
  mentionName,
  mentionedFiles,
  removeMention,
} from "@/utils/MentionSearchUtils";

interface FileMentionsProps {
  /** The draft text: the chips are the files it mentions. */
  text: string;
  /** The project's file paths: only a real path becomes a chip. */
  paths: string[];
  onChange: (text: string) => void;
}

/**
 * The files tagged with `@` in a composer: one chip per file above the input, with
 * the file name and a × that takes the mention out of the text. Shared by the home form and the
 * chat composer, so the two look and behave the same.
 */
export default function FileMentions({
  text,
  paths,
  onChange,
}: FileMentionsProps) {
  const { t } = useTranslation("chat");
  const files = mentionedFiles(text, paths);
  if (files.length === 0) {
    return null;
  }
  return (
    <ul className="mentions" aria-label={t("fileMentions.filesInThisMessage")}>
      {files.map((path) => (
        <li key={path} className="mentions__chip" title={path}>
          <span className="mentions__name">{mentionName(path)}</span>
          <button
            type="button"
            className="mentions__remove"
            aria-label={t("fileMentions.remove", { name: mentionName(path) })}
            onClick={() => onChange(removeMention(text, path))}
          >
            ×
          </button>
        </li>
      ))}
    </ul>
  );
}
