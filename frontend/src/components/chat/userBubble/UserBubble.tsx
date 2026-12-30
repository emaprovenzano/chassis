import "./UserBubble.scss";
import { useState, type ReactNode } from "react";
import { useTranslation } from "react-i18next";
import type { AttachmentInfo } from "@/globals/ts/types/DataInterfaces";
import Modal from "@/components/ui/modal/Modal";
import AttachmentCard from "@/components/chat/attachmentCard/AttachmentCard";
import i18n from "@/libs/lang/i18n";
import {
  attachmentUrl,
  downloadAttachment,
  downloadDraft,
  sessionAttachmentUrl,
} from "@/services/AttachmentsService";
import { isInlineImage } from "@/utils/AttachmentUtils";
import { saveBlob } from "@/utils/DownloadUtils";
import { showErrorToast } from "@/utils/feedback/ToastUtils";

interface UserBubbleProps {
  /** The message text (or its parts), as the thread shows it. */
  children?: ReactNode;
  /** The files sent with the message, shown as cards under the text. */
  attachments?: AttachmentInfo[];
  /** The session whose sent-file route the cards use; without it, the draft route. */
  sessionId?: string;
}

/** The user's message: one bubble for the chat thread, the start page and the event stream. */
export default function UserBubble({
  children,
  attachments = [],
  sessionId,
}: UserBubbleProps) {
  const { t } = useTranslation("chat");
  const [preview, setPreview] = useState<AttachmentInfo | null>(null);
  const hasText =
    children !== null &&
    children !== undefined &&
    children !== false &&
    (typeof children !== "string" || children.length > 0);

  function urlOf(item: AttachmentInfo): string {
    return sessionId
      ? sessionAttachmentUrl(sessionId, item.id)
      : attachmentUrl(item.id);
  }

  async function download(item: AttachmentInfo) {
    try {
      const file = sessionId
        ? await downloadAttachment(sessionId, item.id)
        : await downloadDraft(item.id);
      saveBlob(file.blob, file.name || item.name);
    } catch {
      showErrorToast(i18n.t("common:errors.unknown"));
    }
  }

  function open(item: AttachmentInfo) {
    if (isInlineImage(item.mime)) {
      setPreview(item);
    } else {
      void download(item);
    }
  }

  return (
    <div className="msg-u">
      <div className="who">{t("userBubble.you")}</div>
      {hasText && <div className="msg-u__text">{children}</div>}
      {attachments.length > 0 && (
        <div className="msg-u__files">
          {attachments.map((item) => (
            <AttachmentCard
              key={item.id}
              name={item.name}
              size={item.size}
              mime={item.mime}
              previewUrl={isInlineImage(item.mime) ? urlOf(item) : undefined}
              onOpen={() => open(item)}
            />
          ))}
        </div>
      )}
      {preview && (
        <Modal
          className="att-preview"
          onClose={() => setPreview(null)}
          aria-label={preview.name}
        >
          <img
            className="att-preview__img"
            src={urlOf(preview)}
            alt={preview.name}
          />
          <div className="att-preview__name">{preview.name}</div>
        </Modal>
      )}
    </div>
  );
}
