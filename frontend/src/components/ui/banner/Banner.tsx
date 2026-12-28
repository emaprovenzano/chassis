import type { ReactNode } from "react";
import { CheckCircle, Info, Warning, X } from "@phosphor-icons/react";
import { useTranslation } from "react-i18next";
import IconButton from "@/components/ui/iconButton/IconButton";
import "./Banner.scss";

interface BannerProps {
  variant?: "info" | "warn" | "danger" | "success";
  /** Gives the card form: `icon | title`, the children as the body, the actions below. */
  title?: string;
  /** The actions at the end (one or two buttons): dismiss, retry, the destructive step. */
  action?: ReactNode;
  /** Card form: the action sits at the end of the title row instead of under the body. */
  actionInline?: boolean;
  /** Shows a close button (×) that calls this. */
  onClose?: () => void;
  /** Line form without the tinted background: a reminder, not a problem. */
  light?: boolean;
  /** `alert` interrupts a screen reader, `status` waits for it. */
  role?: "status" | "alert" | "note";
  className?: string;
  children?: ReactNode;
}

const ICONS = {
  info: Info,
  warn: Warning,
  danger: Warning,
  success: CheckCircle,
};

/**
 * A notice in the flow of a page. Line form: `icon | text | action | ×`. Card form (with a
 * `title`): `icon | title`, the body, the actions right-aligned. Toasts and chat notices use it too.
 */
export default function Banner({
  variant = "info",
  title,
  action,
  actionInline = false,
  onClose,
  light = false,
  role,
  className,
  children,
}: BannerProps) {
  const { t } = useTranslation("common");
  const Glyph = ICONS[variant];
  const icon = <Glyph className="ic banner__icon" aria-hidden="true" />;
  const close = onClose && (
    <IconButton
      onClick={onClose}
      aria-label={t("general.dismiss")}
      title={t("general.dismiss")}
    >
      <X className="ic" aria-hidden="true" />
    </IconButton>
  );
  const classes = [
    "banner",
    `banner--${variant}`,
    title !== undefined && "banner--card",
    light && "banner--light",
    className,
  ]
    .filter(Boolean)
    .join(" ");

  if (title !== undefined) {
    return (
      <div className={classes} role={role}>
        <div className="banner__head">
          {icon}
          <span className="banner__title">{title}</span>
          {actionInline && action}
          {close}
        </div>
        {children ? <div className="banner__body">{children}</div> : null}
        {action && !actionInline ? (
          <div className="banner__actions">{action}</div>
        ) : null}
      </div>
    );
  }
  return (
    <div className={classes} role={role}>
      {icon}
      <span className="banner__text">{children}</span>
      {action}
      {close}
    </div>
  );
}
