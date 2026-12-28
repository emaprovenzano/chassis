import type { ReactNode } from "react";
import "./EmptyState.scss";

interface EmptyStateProps {
  /** `empty`: nothing here yet; `loading`: on its way; `error`: it failed (say what to do). */
  tone?: "empty" | "loading" | "error";
  icon?: ReactNode;
  /** The next step: a button. */
  action?: ReactNode;
  className?: string;
  children: ReactNode;
}

/** An empty list, a list on its way, or a list that failed: one sentence and, if any, one action. */
export default function EmptyState({
  tone = "empty",
  icon,
  action,
  className,
  children,
}: EmptyStateProps) {
  return (
    <div
      className={`empty empty--${tone}${className ? ` ${className}` : ""}`}
      role={tone === "error" ? "alert" : "status"}
    >
      {icon && <span className="empty__icon">{icon}</span>}
      <p className="empty__text">{children}</p>
      {action}
    </div>
  );
}
