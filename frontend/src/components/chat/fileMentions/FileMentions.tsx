import { useTranslation } from "react-i18next";
import AttachmentCard from "@/components/chat/attachmentCard/AttachmentCard";
import {
  mentionName,
  mentionedFiles,
  removeMention,
} from "@/utils/MentionSearchUtils";

interface FileMentionsProps {
  /** The draft text: the cards are the files it mentions. */
  text: string;
  /** The project's file paths: only a real path becomes a card. */
  paths: string[];
  onChange: (text: string) => void;
}

/**
 * The files tagged with `@` in a composer: the same cards as the attachments, in the same row
 * above the input, with the path as the second line and a × that takes the mention out.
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
    <>
      {files.map((path) => {
        const name = mentionName(path);
        return (
          <AttachmentCard
            key={path}
            name={name}
            path={path}
            removeLabel={t("fileMentions.remove", { name })}
            onRemove={() => onChange(removeMention(text, path))}
          />
        );
      })}
    </>
  );
}
