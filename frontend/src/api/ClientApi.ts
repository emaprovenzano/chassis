import { ApiError } from "./config/apiClient";

export { registerGlobalErrorListeners } from "./config/apiClient";

/** Whether a caught value is an error answered by the server (it carries `status` and `body`). */
export function isApiError(cause: unknown): cause is ApiError {
  return cause instanceof ApiError;
}
