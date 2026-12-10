// One small wrapper around fetch() that every screen uses.
// It adds the login token, turns error responses into readable messages, and
// tells the app to log out when the token has expired (HTTP 401).

// Empty in development (Vite forwards /api). On Vercel: the Render address of the API.
const BASE = `${(import.meta.env.VITE_API_URL ?? "").replace(/\/+$/, "")}/api/v1`;
const TOKEN_KEY = "returnguard.token";

let token: string | null = sessionStorage.getItem(TOKEN_KEY);
let onUnauthorized: () => void = () => {};

export function setToken(value: string | null) {
  token = value;
  if (value) sessionStorage.setItem(TOKEN_KEY, value);
  else sessionStorage.removeItem(TOKEN_KEY);
}

export function getToken() {
  return token;
}

export function setUnauthorizedHandler(handler: () => void) {
  onUnauthorized = handler;
}

export class ApiError extends Error {
  readonly status: number;

  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

/** FastAPI errors look like {"detail": "text"} or, for 422, {"detail": [{msg, loc}]}. */
export function errorMessage(status: number, body: unknown): string {
  const detail = (body as { detail?: unknown } | null)?.detail;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail) && detail.length > 0) {
    return detail
      .map((d: { loc?: unknown[]; msg?: string }) => {
        const field = d.loc?.filter((p) => p !== "body" && p !== "query").join(".");
        return field ? `${field}: ${d.msg}` : (d.msg ?? "invalid value");
      })
      .join("; ");
  }
  if (status >= 500) {
    return import.meta.env.DEV ? "The API had a problem. Check `docker compose logs api`." : "The server had a problem. Try again in a moment.";
  }
  return `Request failed (HTTP ${status}).`;
}

type Query = Record<string, string | number | boolean | null | undefined>;

export function withQuery(path: string, query?: Query): string {
  if (!query) return path;
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(query)) {
    if (value !== undefined && value !== null && value !== "") params.set(key, String(value));
  }
  const qs = params.toString();
  return qs ? `${path}?${qs}` : path;
}

/** True once the API answers its liveness check. Used to notice a sleeping free-tier server. */
export async function pingHealth(signal?: AbortSignal): Promise<boolean> {
  try {
    const response = await fetch(`${BASE}/health`, { signal });
    return response.ok;
  } catch {
    return false;
  }
}

async function request(path: string, init: RequestInit = {}): Promise<Response> {
  const headers = new Headers(init.headers);
  if (token) headers.set("Authorization", `Bearer ${token}`);
  let response: Response;
  try {
    response = await fetch(`${BASE}${path}`, { ...init, headers });
  } catch {
    throw new ApiError(
      0,
      import.meta.env.DEV
        ? "Cannot reach the API. Is `docker compose up` running?"
        : "Cannot reach the server. It may be starting up; try again in a minute.",
    );
  }
  if (response.status === 401 && token) {
    setToken(null);
    onUnauthorized();
  }
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    throw new ApiError(response.status, errorMessage(response.status, body));
  }
  return response;
}

export async function get<T>(path: string, query?: Query): Promise<T> {
  const response = await request(withQuery(path, query));
  return (await response.json()) as T;
}

export async function send<T>(method: "POST" | "PUT", path: string, body: unknown, query?: Query): Promise<T> {
  const response = await request(withQuery(path, query), {
    method,
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  return (await response.json()) as T;
}

export async function postForm<T>(path: string, form: Record<string, string>): Promise<T> {
  const response = await request(path, {
    method: "POST",
    headers: { "Content-Type": "application/x-www-form-urlencoded" },
    body: new URLSearchParams(form),
  });
  return (await response.json()) as T;
}

/** Downloads a file that needs the login token (a plain <a href> cannot send it). */
export async function download(path: string, filename: string): Promise<void> {
  const response = await request(path);
  const url = URL.createObjectURL(await response.blob());
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  link.click();
  URL.revokeObjectURL(url);
}
