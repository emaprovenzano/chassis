import "./ProgressResult.scss";
import { CheckCircle, XCircle } from "@phosphor-icons/react";
import type { ProgressResultState } from "@/globals/ts/types/DataInterfaces";
import Button from "@/components/ui/button/Button";
import Spinner from "@/components/ui/spinner/Spinner";

interface ProgressResultProps {
  /** What the action is doing: on its way, done, or failed. */
  state: ProgressResultState;
  /** One line: what is running, what worked, or what went wrong. */
  message: string;
  /** The reason under the message, in the error state (the server's own line, when there is one). */
  detail?: string | null;
  /** The one action: "Next" once done, "Try again" on error. None while running. */
  action?: { label: string; onClick: () => void };
  className?: string;
}

/**
 * The whole view of a long action, instead of the form that started it: a spinner and
 * what it is doing, a check and the done message with its way on, or the X and the reason with
 * "Try again". It holds no domain code, so any dialog can use it.
 */
export default function ProgressResult({
  state,
  message,
  detail,
  action,
  className,
}: ProgressResultProps) {
  return (
    <div
      className={`progress-result progress-result--${state}${className ? ` ${className}` : ""}`}
      role={state === "error" ? "alert" : "status"}
      aria-live="polite"
    >
      <span className="progress-result__icon">
        {state === "running" ? (
          <Spinner label={message} />
        ) : state === "ok" ? (
          <CheckCircle weight="fill" aria-hidden="true" />
        ) : (
          <XCircle weight="fill" aria-hidden="true" />
        )}
      </span>
      <p className="progress-result__message">{message}</p>
      {state === "error" && detail && (
        <p className="progress-result__detail">{detail}</p>
      )}
      {state !== "running" && action && (
        <Button variant="primary" onClick={action.onClick}>
          {action.label}
        </Button>
      )}
    </div>
  );
}
