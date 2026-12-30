import { projectUrl } from "@/api/config/projectUrl";
import type { Health } from "@/globals/ts/types/ResInterfaces";

export class ApiError extends Error {
  readonly status: number;
  readonly body: unknown;

  constructor(status: number, message: string, body: unknown = null) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.body = body;
  }
}

/** FastAPI validation errors (a list of `{loc, msg}`): "field: what is wrong" per entry. */
function validationText(detail: unknown): string | null {
  if (!Array.isArray(detail)) {
    return null;
  }
  const lines = detail.flatMap((item) => {
    if (item === null || typeof item !== "object") {
      return [];
    }
    const { loc, msg } = item as { loc?: unknown; msg?: unknown };
    if (typeof msg !== "string") {
      return [];
    }
    const field = Array.isArray(loc)
      ? loc.filter((part) => part !== "body").join(".")
      : "";
    return [field ? `${field}: ${msg}` : msg];
  });
  return lines.length > 0 ? lines.join("; ") : null;
}

function errorMessage(status: number, data: unknown): string {
  if (typeof data === "string" && data.trim()) {
    return data;
  }
  if (data !== null && typeof data === "object") {
    const record = data as Record<string, unknown>;
    const detail = record.detail ?? record.error ?? record.message;
    if (typeof detail === "string" && detail.trim()) {
      return detail;
    }
    const coded = (detail as { message?: unknown } | null)?.message;
    if (typeof coded === "string" && coded.trim()) {
      return coded; // a planned refusal: its code and parameters travel in the body
    }
    const fields = validationText(detail);
    if (fields) {
      return fields;
    }
  }
  return `Request failed with status ${status}`;
}

type HttpMethod = "GET" | "POST" | "PUT" | "PATCH" | "DELETE";

/** Send a request without waiting for the auth exchange; only the health call may use this. */
async function send<T>(
  method: HttpMethod,
  path: string,
  body?: unknown
): Promise<T> {
  const headers: Record<string, string> = { Accept: "application/json" };
  const init: RequestInit = { method, headers, credentials: "include" };
  if (body !== undefined) {
    headers["Content-Type"] = "application/json";
    init.body = JSON.stringify(body);
  }

  let response: Response;
  try {
    response = await fetch(projectUrl(path), init);
  } catch (cause) {
    throw new ApiError(
      0,
      cause instanceof Error ? cause.message : "Network error",
      cause
    );
  }

  const text = await response.text();
  let data: unknown = null;
  if (text) {
    try {
      data = JSON.parse(text);
    } catch {
      data = text;
    }
  }

  if (!response.ok) {
    throw new ApiError(
      response.status,
      errorMessage(response.status, data),
      data
    );
  }
  return data as T;
}

/** A file the server builds on request: its bytes and the name it suggests (`Content-Disposition`). */
export async function apiDownload(
  path: string
): Promise<{ blob: Blob; name: string }> {
  await authReady();
  let response: Response;
  try {
    response = await fetch(projectUrl(path), { credentials: "include" });
  } catch (cause) {
    throw new ApiError(
      0,
      cause instanceof Error ? cause.message : "Network error",
      cause
    );
  }
  if (!response.ok) {
    const text = await response.text();
    let data: unknown = text;
    try {
      data = JSON.parse(text);
    } catch {
      // not JSON: the text itself is the message
    }
    throw new ApiError(
      response.status,
      errorMessage(response.status, data),
      data
    );
  }
  const disposition = response.headers.get("content-disposition") ?? "";
  const name = /filename="?([^";]+)"?/.exec(disposition)?.[1] ?? "download";
  return { blob: await response.blob(), name };
}

/** Send a UI error to the server log; never throws and never recurses into the API layer. */
export function reportClientError(
  path: string,
  status: number | null,
  message: string
): void {
  try {
    void fetch(projectUrl("/api/client-log"), {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      credentials: "include",
      // The page often reloads right after an error: keepalive lets the report finish, where an
      // aborted body reached the server as a 400 "error parsing the body".
      keepalive: true,
      body: JSON.stringify({ path, status, message: message.slice(0, 500) }),
    }).catch(() => undefined);
  } catch {
    // Reporting must never break the UI.
  }
}

/** Report uncaught errors and unhandled rejections of the page; called once, before the first render. */
export function registerGlobalErrorListeners(): void {
  window.addEventListener("error", (event: ErrorEvent) => {
    reportClientError(
      window.location.pathname,
      null,
      event.message || "Uncaught error"
    );
  });
  window.addEventListener(
    "unhandledrejection",
    (event: PromiseRejectionEvent) => {
      const reason = event.reason;
      const message = reason instanceof Error ? reason.message : String(reason);
      reportClientError(
        window.location.pathname,
        null,
        `Unhandled rejection: ${message}`
      );
    }
  );
}

async function request<T>(
  method: HttpMethod,
  path: string,
  body?: unknown
): Promise<T> {
  await authReady();
  try {
    return await send<T>(method, path, body);
  } catch (cause) {
    if (cause instanceof ApiError && cause.status !== 401) {
      reportClientError(path, cause.status, cause.message);
    }
    throw cause;
  }
}

export function apiGet<T>(path: string): Promise<T> {
  return request<T>("GET", path);
}

export function apiPost<T>(path: string, body: unknown = {}): Promise<T> {
  return request<T>("POST", path, body);
}

export function apiPut<T>(path: string, body: unknown = {}): Promise<T> {
  return request<T>("PUT", path, body);
}

export function apiPatch<T>(path: string, body: unknown = {}): Promise<T> {
  return request<T>("PATCH", path, body);
}

export function apiDelete<T = unknown>(path: string): Promise<T> {
  return request<T>("DELETE", path);
}

/** A raw-body POST (a file upload): the answer is JSON like every other call. */
export async function apiPostRaw<T>(
  path: string,
  body: BodyInit,
  headers: Record<string, string> = {}
): Promise<T> {
  await authReady();
  let response: Response;
  try {
    response = await fetch(projectUrl(path), {
      method: "POST",
      headers: { Accept: "application/json", ...headers },
      credentials: "include",
      body,
    });
  } catch (cause) {
    throw new ApiError(
      0,
      cause instanceof Error ? cause.message : "Network error",
      cause
    );
  }
  const text = await response.text();
  let data: unknown = null;
  if (text) {
    try {
      data = JSON.parse(text);
    } catch {
      data = text;
    }
  }
  if (!response.ok) {
    throw new ApiError(
      response.status,
      errorMessage(response.status, data),
      data
    );
  }
  return data as T;
}

const HEALTH_PATH = "/api/health";

let healthRequest: Promise<Health> | null = null;

/** Fetch health once per page load. */
export function fetchHealth(): Promise<Health> {
  healthRequest ??= send<Health>("GET", HEALTH_PATH);
  return healthRequest;
}

let authReadyRequest: Promise<void> | null = null;

/**
 * Resolve once the first health check has settled, so API calls never race it.
 * A failed check is swallowed here: the real request fails on its own.
 */
export function authReady(): Promise<void> {
  authReadyRequest ??= fetchHealth().then(
    () => undefined,
    () => undefined
  );
  return authReadyRequest;
}
