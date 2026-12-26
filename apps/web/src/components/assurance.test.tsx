import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { AutomationSwitch } from "./automation-switch";
import { ComplianceDetail } from "./compliance-detail";
import { Knowledge } from "./knowledge";
import { Reports } from "./reports";

let permissions: string[] = [];
vi.mock("@/lib/session", () => ({
  useSession: () => ({
    can: (p: string) => permissions.includes(p),
    me: { permissions, all_projects: true },
  }),
}));

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

function server(answer: (url: string) => object) {
  const calls: { url: string; method: string; body: Record<string, unknown> | null }[] = [];
  vi.stubGlobal("fetch", async (url: string, init: RequestInit) => {
    calls.push({
      url,
      method: init.method ?? "GET",
      body: init.body ? JSON.parse(init.body as string) : null,
    });
    return new Response(JSON.stringify(answer(url)), { status: 200 });
  });
  return calls;
}

const compliance = {
  shipment_id: "s1",
  reference: "SHP-1",
  version: 4,
  international: true,
  findings_id: "abc123",
  findings: [
    { code: "missing_document", severity: "problem", message: "There is no packing list.", document_id: null },
  ],
  hs_suggestions: [{ item: "T-shirts", code: "6109", description: "Knitted shirts" }],
  rules_version: "2026.1",
  disclaimer: "Not a determination.",
  review: null,
};

describe("compliance", () => {
  it("records a review against the version that was read", async () => {
    permissions = ["compliance:view", "compliance:review"];
    const calls = server(() => compliance);
    render(<ComplianceDetail id="s1" />);
    expect(await screen.findByText("There is no packing list.")).toBeTruthy();
    expect(screen.getByText("Not a determination.")).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Outcome"), { target: { value: "blocked" } });
    fireEvent.click(screen.getByRole("button", { name: "Record review" }));
    await waitFor(() => expect(calls.some((c) => c.method === "POST")).toBe(true));
    expect(calls.find((c) => c.method === "POST")?.body).toEqual({
      status: "blocked",
      note: "",
      version: 4,
      findings_id: "abc123",
    });
  });
});

const report = {
  kind: "shipments",
  title: "Shipment report",
  columns: ["Reference", "Status"],
  rows: [["SHP-1", "booked"]],
  total: 1,
  truncated: false,
  summary: ["1 shipments."],
  filters: {},
  generated_at: "2026-03-01T10:00:00Z",
  generated_by: "Asha",
};

describe("reports", () => {
  it("shows the report and links the files with the same filters", async () => {
    permissions = ["shipments:view", "reports:export"];
    server((url) => (url.includes("history") ? { items: [], total: 0 } : report));
    render(<Reports />);
    expect(await screen.findByText("1 shipments.")).toBeTruthy();
    fireEvent.change(screen.getByLabelText("From"), { target: { value: "2026-01-01" } });
    const link = await screen.findByRole("link", { name: "Download PDF" });
    expect(link.getAttribute("href")).toBe(
      "/api/v1/reports/shipments/file?date_from=2026-01-01&format=pdf",
    );
  });

  it("warns when only part of the records are included", async () => {
    permissions = ["shipments:view"];
    server((url) =>
      url.includes("history") ? { items: [], total: 0 } : { ...report, truncated: true },
    );
    render(<Reports />);
    expect((await screen.findByRole("alert")).textContent).toContain("incomplete");
  });

  it("says why a download failed instead of saving the error as a file", async () => {
    permissions = ["shipments:view", "reports:export"];
    server((url) => (url.includes("history") ? { items: [], total: 0 } : report));
    render(<Reports />);
    const link = await screen.findByRole("link", { name: "Download CSV" });
    vi.stubGlobal(
      "fetch",
      async () =>
        new Response(JSON.stringify({ error: { code: "forbidden", message: "Not allowed now" } }), {
          status: 403,
        }),
    );
    fireEvent.click(link);
    expect((await screen.findByRole("alert")).textContent).toContain("Not allowed now");
  });

  it("offers no files without the export permission", async () => {
    permissions = ["shipments:view"];
    server((url) => (url.includes("history") ? { items: [], total: 0 } : report));
    render(<Reports />);
    expect(await screen.findByText("1 shipments.")).toBeTruthy();
    expect(screen.queryByRole("link", { name: "Download PDF" })).toBeNull();
  });
});

describe("procedures", () => {
  it("searches the approved procedures", async () => {
    permissions = ["knowledge:view"];
    const calls = server((url) =>
      url.includes("search")
        ? { items: [{ id: "k1", title: "Damaged goods", category: "claims", excerpt: "Claim it.", approved_at: null }] }
        : { items: [], total: 0 },
    );
    render(<Knowledge />);
    fireEvent.change(screen.getByLabelText("Search procedures"), { target: { value: "damage" } });
    fireEvent.click(screen.getByRole("button", { name: "Search" }));
    expect(await screen.findByText("Claim it.")).toBeTruthy();
    expect(calls.some((c) => c.url.includes("q=damage"))).toBe(true);
    expect(screen.queryByText("Write a procedure")).toBeNull();
  });
});

describe("automation", () => {
  it("turns the policy on", async () => {
    const calls = server(() => ({ escalate_overdue: false, stopped_by_deployment: false }));
    render(<AutomationSwitch />);
    fireEvent.click(await screen.findByRole("button", { name: "Turn on" }));
    await waitFor(() => expect(calls.some((c) => c.method === "PUT")).toBe(true));
    expect(calls.find((c) => c.method === "PUT")?.body).toEqual({ escalate_overdue: true });
  });
});
