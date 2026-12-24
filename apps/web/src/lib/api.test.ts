import { afterEach, describe, expect, it, vi } from "vitest";

import { api, ApiError, setCsrfToken, setUnauthorizedHandler } from "./api";

function respond(status: number, body?: unknown) {
  const fetchMock = vi.fn().mockImplementation(async () =>
    new Response(body === undefined ? null : JSON.stringify(body), { status }),
  );
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

afterEach(() => {
  vi.unstubAllGlobals();
  setCsrfToken(null);
});

describe("api", () => {
  it("adds the CSRF header on writes only", async () => {
    setCsrfToken("token-1");
    const fetchMock = respond(200, {});
    await api("/projects", { method: "POST", body: { name: "A" } });
    await api("/projects");
    expect(fetchMock.mock.calls[0][0]).toBe("/api/v1/projects");
    expect(fetchMock.mock.calls[0][1].headers["X-CSRF-Token"]).toBe("token-1");
    expect(fetchMock.mock.calls[1][1].headers["X-CSRF-Token"]).toBeUndefined();
  });

  it("builds a query string and skips empty values", async () => {
    const fetchMock = respond(200, {});
    await api("/audit-logs", { query: { page: 2, entity_type: "" } });
    expect(fetchMock.mock.calls[0][0]).toBe("/api/v1/audit-logs?page=2");
  });

  it("returns undefined for 204", async () => {
    respond(204);
    await expect(api("/auth/logout", { method: "POST" })).resolves.toBeUndefined();
  });

  it("throws ApiError with the server code and message", async () => {
    respond(409, { error: { code: "last_admin", message: "Needs an administrator" } });
    await expect(api("/users/1", { method: "PATCH", body: {} })).rejects.toMatchObject({
      status: 409,
      code: "last_admin",
      message: "Needs an administrator",
    });
  });

  it("survives a non-JSON error such as the API being down", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response("Bad gateway", { status: 502 })));
    await expect(api("/projects")).rejects.toBeInstanceOf(ApiError);
  });

  it("calls the unauthorized handler on 401, but not for a failed sign-in", async () => {
    const handler = vi.fn();
    setUnauthorizedHandler(handler);
    respond(401, { error: { code: "not_authenticated", message: "Sign in" } });
    await expect(api("/projects")).rejects.toThrow();
    await expect(api("/auth/login", { method: "POST", body: {} })).rejects.toThrow();
    expect(handler).toHaveBeenCalledTimes(1);
  });
});

describe("api uploads", () => {
  it("sends FormData as is, so the browser sets the boundary", async () => {
    setCsrfToken("token-2");
    const fetchMock = respond(200, {});
    const form = new FormData();
    await api("/shipments/import", { method: "POST", body: form });
    const init = fetchMock.mock.calls[0][1];
    expect(init.body).toBe(form);
    expect(init.headers["Content-Type"]).toBeUndefined();
    expect(init.headers["X-CSRF-Token"]).toBe("token-2");
  });
});
