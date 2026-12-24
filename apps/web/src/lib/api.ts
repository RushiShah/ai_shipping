export class ApiError extends Error {
  constructor(
    public status: number,
    public code: string,
    message: string,
  ) {
    super(message);
  }
}

let csrfToken: string | null = null;
// A full page load on purpose: it discards everything held for the old session.
// eslint-disable-next-line @next/next/no-location-assign-relative-destination
let onUnauthorized = () => window.location.assign("/login");

export function setCsrfToken(token: string | null) {
  csrfToken = token;
}

export function setUnauthorizedHandler(handler: () => void) {
  onUnauthorized = handler;
}

type Init = {
  method?: "GET" | "POST" | "PUT" | "PATCH" | "DELETE";
  body?: unknown;
  query?: Record<string, string | number | boolean | null | undefined>;
};

export async function api<T>(path: string, init: Init = {}): Promise<T> {
  const method = init.method ?? "GET";
  const headers: Record<string, string> = {};
  const isForm = init.body instanceof FormData;
  if (init.body !== undefined && !isForm) headers["Content-Type"] = "application/json";
  if (method !== "GET" && csrfToken) headers["X-CSRF-Token"] = csrfToken;

  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(init.query ?? {})) {
    if (value !== undefined && value !== null && value !== "") params.set(key, String(value));
  }
  const query = params.size ? `?${params}` : "";

  const response = await fetch(`/api/v1${path}${query}`, {
    method,
    headers,
    credentials: "same-origin",
    body: isForm
      ? (init.body as FormData)
      : init.body === undefined
        ? undefined
        : JSON.stringify(init.body),
  });
  if (response.ok) {
    return (response.status === 204 ? undefined : await response.json()) as T;
  }
  const error = await response
    .json()
    .then((data) => data?.error)
    .catch(() => undefined);
  if (response.status === 401 && path !== "/auth/login") onUnauthorized();
  throw new ApiError(
    response.status,
    error?.code ?? "unavailable",
    error?.message ?? "The service is unavailable. Try again shortly.",
  );
}
