import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { Approvals } from "./approvals";
import { ExceptionDetail } from "./exception-detail";

let permissions: string[] = [];
vi.mock("@/lib/session", () => ({
  useSession: () => ({
    can: (p: string) => permissions.includes(p),
    me: { user: { id: "u1" }, permissions, all_projects: true },
  }),
}));

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const found = {
  id: "e1",
  category: "delivery_delay",
  severity: "high",
  status: "open",
  title: "SHP-1 is late",
  owner_name: null,
  owner_id: null,
  due_at: "2026-03-01T10:00:00Z",
  overdue: true,
  source: "detected",
  opened_at: "2026-02-28T10:00:00Z",
  shipment: { id: "s1", reference: "SHP-1" },
  invoice_document_id: null,
  document_set_id: null,
  detail: "",
  resolution: null,
  resolved_at: null,
  hours_to_resolve: null,
  version: 3,
  history: [{ kind: "opened", text: "Opened", by: null, at: "2026-02-28T10:00:00Z" }],
};

const investigation = {
  summary: "SHP-1 is late. Severity high, open.",
  evidence: [{ kind: "fact", text: "SHP-1 is in transit.", links: [] }],
  recommendations: [
    { action: "notify_customer", label: "Notify customer", reason: "Tell them", subject_id: "s1" },
  ],
  generated_by: "Fixed rules",
};

const request = {
  id: "a1",
  action: "notify_customer",
  label: "Notify customer",
  subject_id: "s1",
  subject_type: "shipment",
  subject_label: "SHP-1",
  preview: ["A message about SHP-1."],
  reason: "Late",
  status: "pending",
  requested_by: "Operator",
  requested_at: "2026-03-01T10:00:00Z",
  expires_at: "2026-03-04T10:00:00Z",
  decided_by: null,
  decision_note: "",
  executed_at: null,
  result: null,
  error: null,
  can_decide: true,
  can_cancel: false,
};

/** Answers reads by path, and records every write. */
function server(pending: object = request, answer: object = pending) {
  const writes: { url: string; method: string; body: Record<string, unknown> }[] = [];
  vi.stubGlobal("fetch", async (url: string, init: RequestInit) => {
    const reply = (data: object) => new Response(JSON.stringify(data), { status: 200 });
    if (init.method && init.method !== "GET") {
      const body = JSON.parse((init.body as string) ?? "{}");
      writes.push({ url, method: init.method, body });
      if (body.dry_run) return reply({ dry_run: true, preview: ["A message would be sent."] });
      return reply(url.includes("/actions") ? answer : found);
    }
    if (url.includes("/investigation")) return reply(investigation);
    if (url.includes("/actions")) return reply({ items: [pending], total: 1 });
    return reply(found);
  });
  return writes;
}

describe("exception detail", () => {
  it("shows the history and saves a status change with the version read", async () => {
    permissions = ["exceptions:view", "exceptions:update"];
    const writes = server();
    render(<ExceptionDetail id="e1" />);
    expect(await screen.findByText("Opened")).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Status"), { target: { value: "in_progress" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(writes).toHaveLength(1));
    expect(writes[0].method).toBe("PATCH");
    expect(writes[0].body).toMatchObject({ version: 3, status: "in_progress" });
  });

  it("previews a recommended action before asking for approval", async () => {
    permissions = ["exceptions:view", "approvals:view", "shipments:update"];
    const writes = server();
    render(<ExceptionDetail id="e1" />);
    fireEvent.click(await screen.findByRole("button", { name: "Investigate" }));
    fireEvent.click(await screen.findByRole("button", { name: "Notify customer" }));
    fireEvent.change(screen.getByLabelText("Message"), { target: { value: "Running late" } });
    expect(screen.queryByRole("button", { name: "Ask for approval" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Preview" }));
    expect(await screen.findByText("A message would be sent.")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Ask for approval" }));
    await waitFor(() => expect(writes).toHaveLength(2));
    expect(writes[0].body).toMatchObject({ dry_run: true });
    expect(writes[1].body).toMatchObject({
      action: "notify_customer",
      subject_id: "s1",
      args: { message: "Running late" },
      dry_run: false,
    });
  });

  it("leaves the severity to the server unless one is chosen", async () => {
    permissions = ["exceptions:view", "approvals:view", "exceptions:update"];
    const writes = server();
    investigation.recommendations.push({
      action: "escalate_exception",
      label: "Escalate",
      reason: "Overdue",
      subject_id: "e1",
    });
    render(<ExceptionDetail id="e1" />);
    fireEvent.click(await screen.findByRole("button", { name: "Investigate" }));
    fireEvent.click(await screen.findByRole("button", { name: "Escalate" }));
    fireEvent.click(screen.getByRole("button", { name: "Preview" }));
    await waitFor(() => expect(writes).toHaveLength(1));
    expect(writes[0].body.args).toEqual({});
    investigation.recommendations.pop();
  });

  it("offers no changes to someone who may only look", async () => {
    permissions = ["exceptions:view"];
    server();
    render(<ExceptionDetail id="e1" />);
    expect(await screen.findByText("Opened")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Save" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Add comment" })).toBeNull();
  });
});

describe("approvals", () => {
  it("approves a waiting request with a note", async () => {
    const writes = server();
    render(<Approvals />);
    expect(await screen.findByText("A message about SHP-1.")).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Note"), { target: { value: "Fine" } });
    fireEvent.click(screen.getByRole("button", { name: "Approve" }));
    await waitFor(() => expect(writes).toHaveLength(1));
    expect(writes[0].url).toContain("/actions/a1/decide");
    expect(writes[0].body).toEqual({ decision: "approve", note: "Fine" });
  });

  it("keeps the reason on screen when an approved action could not be done", async () => {
    server(request, { ...request, status: "failed", error: "The carrier service is not active" });
    render(<Approvals />);
    fireEvent.click(await screen.findByRole("button", { name: "Approve" }));
    expect((await screen.findByRole("alert")).textContent).toContain(
      "The carrier service is not active",
    );
  });

  it("offers no decision to someone who may not make one", async () => {
    server({ ...request, can_decide: false });
    render(<Approvals />);
    expect(await screen.findByText("A message about SHP-1.")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Approve" })).toBeNull();
  });
});
