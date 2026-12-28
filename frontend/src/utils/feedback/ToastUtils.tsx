// The only place that calls toast(). Everything else uses these helpers (through a service).
import { toast } from "react-toastify";

import Toast, { type ToastVariant } from "@/components/ui/toast/Toast";

export interface ToastAction {
  label: string;
  onAction: () => void;
}

function show(variant: ToastVariant, text: string, action?: ToastAction) {
  toast(
    ({ closeToast }) => (
      <Toast
        text={text}
        variant={variant}
        actionLabel={action?.label}
        onAction={
          action
            ? () => {
                action.onAction();
                closeToast();
              }
            : undefined
        }
        onClose={closeToast}
      />
    ),
    // A toast with an action stays until the action or the × closes it.
    { autoClose: action ? false : variant === "error" ? 8000 : 5000 }
  );
}

export const showSuccessToast = (text: string) => show("success", text);

export const showWarnToast = (text: string) => show("warn", text);

export const showInfoToast = (text: string, action?: ToastAction) =>
  show("info", text, action);

export const showErrorToast = (text: string, action?: ToastAction) =>
  show("error", text, action);
