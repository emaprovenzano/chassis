import { isApiError } from "@/api/ClientApi";
import i18n from "@/libs/lang/i18n";
import { OpRes, type OpFail } from "@/utils/enums/ActionOps";
import { showErrorToast } from "@/utils/feedback/ToastUtils";
import { planMessageText } from "@/utils/PlanMessageUtils";

export { registerGlobalErrorListeners } from "@/api/ClientApi";

/** The message of a failed request, or the fallback when it has none. */
export function errorText(cause: unknown, fallback: string): string {
  if (isApiError(cause)) {
    const detail = bodyOf<{
      detail?: {
        code?: unknown;
        params?: Record<string, string | number>;
        message?: unknown;
      };
    }>(cause)?.detail;
    const message = typeof detail?.message === "string" ? detail.message : "";
    if (typeof detail?.code === "string") {
      // A planned refusal of the server: translated by its code, never its English sentence.
      if (i18n.exists(`project:planMessages.${detail.code}`)) {
        return planMessageText({
          code: detail.code,
          params: detail.params,
          text: message || cause.message,
        });
      }
      // A coded error: a short recap in the person's language; the log has the rest.
      const template = `common:errors.${detail.code}`;
      return i18n.exists(template)
        ? i18n.t(template, { ...detail.params })
        : i18n.t("common:errors.unknown");
    }
    // No code: the backend's text is technical and already in server.log. The person gets a
    // generic recap and is told where the details are.
    return i18n.t("common:errors.unknown");
  }
  return cause instanceof Error && cause.message ? cause.message : fallback;
}

/** The one error path of a service: one toast with the server's message (or the fallback). */
export function failWithToast(cause: unknown, fallback: string): OpFail {
  showErrorToast(errorText(cause, fallback));
  return OpRes.fail;
}

/** A call to the server: its data, or `OpRes.fail` after the toast. */
export async function guarded<T>(
  call: () => Promise<T>,
  fallback: string
): Promise<T | OpFail> {
  try {
    return await call();
  } catch (cause) {
    return failWithToast(cause, fallback);
  }
}

/** A call to the server with nothing to return: `OpRes.success`, or `OpRes.fail` after the toast. */
export async function guardedOp(
  call: () => Promise<unknown>,
  fallback: string
): Promise<OpRes> {
  const res = await guarded(call, fallback);
  return res === OpRes.fail ? OpRes.fail : OpRes.success;
}

/** The status of a failed request (`null` for anything else): services branch on it, callers never do. */
export function statusOf(cause: unknown): number | null {
  return isApiError(cause) ? cause.status : null;
}

/** The JSON body of a failed request, when it has one. */
export function bodyOf<T extends object>(cause: unknown): T | null {
  return isApiError(cause) && cause.body && typeof cause.body === "object"
    ? (cause.body as T)
    : null;
}
