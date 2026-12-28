import "./Toast.scss";
import Banner from "@/components/ui/banner/Banner";
import Button from "@/components/ui/button/Button";

export type ToastVariant = "success" | "warn" | "info" | "error";

interface ToastProps {
  text: string;
  variant?: ToastVariant;
  actionLabel?: string;
  onAction?: () => void;
  onClose: () => void;
}

const BANNER_VARIANTS = {
  success: "success",
  warn: "warn",
  info: "info",
  error: "danger",
} as const;

/** The body of a toast (`utils/feedback/ToastUtils`): the card form of `Banner`, one message, one optional action, a dismiss button. */
export default function Toast({
  text,
  variant = "error",
  actionLabel,
  onAction,
  onClose,
}: ToastProps) {
  return (
    <Banner
      className={`toast toast--${variant}`}
      variant={BANNER_VARIANTS[variant]}
      role="status"
      title={text}
      onClose={onClose}
      action={
        actionLabel && onAction ? (
          <Button size="sm" onClick={onAction}>
            {actionLabel}
          </Button>
        ) : undefined
      }
    />
  );
}
