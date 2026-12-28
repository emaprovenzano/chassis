import type { ReactNode } from "react";
import StatusText from "@/components/ui/statusText/StatusText";

/** The body of an onboarding step and its footer: Back or Skip on the left, the way on on the right. */
export default function StepShell({
  children,
  left,
  right,
  error,
}: {
  children: ReactNode;
  left?: ReactNode;
  right: ReactNode;
  error?: string | null;
}) {
  return (
    <>
      <div className="modal__body onb-body">
        {children}
        {error && (
          <StatusText variant="form-error" role="alert">
            {error}
          </StatusText>
        )}
      </div>
      <footer className="modal-acts">
        {left ?? <span />}
        <div className="modal-acts__end">{right}</div>
      </footer>
    </>
  );
}
