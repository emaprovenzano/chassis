import "./AttachmentCard.scss";
import { useTranslation } from "react-i18next";
import {
  ArrowClockwise,
  File,
  FileAudio,
  FileCode,
  FileImage,
  FilePdf,
  FileText,
  FileVideo,
  FileZip,
} from "@phosphor-icons/react";
import Spinner from "@/components/ui/spinner/Spinner";
import {
  attachmentIconKind,
  formatAttachmentSize,
  type AttachmentIconKind,
} from "@/utils/AttachmentUtils";
import type { AttachmentStatus } from "@/hooks/useAttachments";

const ICONS: Record<AttachmentIconKind, typeof File> = {
  image: FileImage,
  pdf: FilePdf,
  video: FileVideo,
  audio: FileAudio,
  zip: FileZip,
  code: FileCode,
  text: FileText,
  file: File,
};

interface AttachmentCardProps {
  name: string;
  size?: number;
  mime?: string;
  /** The path shown as the second line of an `@` file card instead of the size. */
  path?: string;
  status?: AttachmentStatus;
  previewUrl?: string;
  /** Remove button (a draft in a composer or an `@` card); omitted on sent cards. */
  onRemove?: () => void;
  removeLabel?: string;
  /** Retry button of a failed upload. */
  onRetry?: () => void;
  /** Sent cards: open the image or download the file. */
  onOpen?: () => void;
  className?: string;
}

/**
 * One attachment card, shared by the composer, the `@` files and the sent messages: a thumbnail
 * or a type icon on the left, the name and its size (or path) on the right.
 */
export default function AttachmentCard({
  name,
  size,
  mime,
  path,
  status = "ready",
  previewUrl,
  onRemove,
  removeLabel,
  onRetry,
  onOpen,
  className,
}: AttachmentCardProps) {
  const { t } = useTranslation("chat");
  const Icon = ICONS[attachmentIconKind(name, mime)];
  const classes = [
    "att-card",
    status === "failed" && "att-card--failed",
    status === "uploading" && "att-card--uploading",
    onOpen && "att-card--clickable",
    className,
  ]
    .filter(Boolean)
    .join(" ");
  const meta = path ?? (size === undefined ? "" : formatAttachmentSize(size));
  return (
    <div className={classes}>
      <div className="att-card__thumb">
        {status === "uploading" ? (
          <Spinner label={name} />
        ) : status === "failed" && onRetry ? (
          <button
            type="button"
            className="att-card__retry"
            aria-label={t("attachments.retry")}
            title={t("attachments.retry")}
            onClick={onRetry}
          >
            <ArrowClockwise className="ic" aria-hidden="true" />
          </button>
        ) : previewUrl ? (
          <img className="att-card__img" src={previewUrl} alt="" />
        ) : (
          <Icon className="ic" aria-hidden="true" />
        )}
      </div>
      <div className="att-card__body">
        {onOpen ? (
          <button
            type="button"
            className="att-card__name"
            title={name}
            onClick={onOpen}
          >
            {name}
          </button>
        ) : (
          <span className="att-card__name" title={name}>
            {name}
          </span>
        )}
        {status === "failed" ? (
          <span
            className="att-card__meta att-card__meta--failed"
            title={t("attachments.failed")}
          >
            {t("attachments.failed")}
          </span>
        ) : (
          <span className="att-card__meta" title={path}>
            {meta}
          </span>
        )}
      </div>
      {onRemove && (
        <button
          type="button"
          className="att-card__remove"
          aria-label={removeLabel ?? t("attachments.remove", { name })}
          title={removeLabel ?? t("attachments.remove", { name })}
          onClick={onRemove}
        >
          ×
        </button>
      )}
    </div>
  );
}
