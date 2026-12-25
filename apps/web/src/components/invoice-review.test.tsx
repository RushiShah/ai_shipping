import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { InvoiceReview } from "./invoice-review";
import type { Schemas } from "@/lib/me";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const flag: Schemas["FlagOut"] = {
  id: "f1",
  kind: "freight_above",
  section_row: "s1",
  line_row: "c1",
  billed: "600.00",
  expected: "500.00",
  message: "Freight billed at USD 600.00; the agreed price is USD 500.00.",
  judgement: null,
  note: null,
  judged_by: null,
};

function invoice(extra: Partial<Schemas["InvoiceDetail"]> = {}): Schemas["InvoiceDetail"] {
  return {
    id: "i1",
    filename: "bill.pdf",
    content_type: "application/pdf",
    status: "in_review",
    error: null,
    uploaded_at: "2026-03-01T10:00:00Z",
    version: 3,
    review_version: 2,
    data: { shipments: [], charges: [] },
    confidence: {},
    pages: {},
    checked: [],
    missing: [],
    unchecked: [],
    changes: [],
    simulated: true,
    carrier: { id: "c", name: "Northwind Test Carrier" },
    invoice_number: "NTC-1",
    currency: "USD",
    tax: "0.00",
    total: "600.00",
    sections: [
      {
        row: "s1",
        tracking_number: "NTC000000001",
        reference: null,
        shipment: { id: "sh1", reference: "REF-1" },
        billed: "600.00",
        expected: "500.00",
        difference: "100.00",
        lines: [{ row: "c1", name: "Freight", kind: "freight", amount: "600.00" }],
      },
    ],
    loose: [],
    flags: [flag],
    recommendation: null,
    recommendation_note: null,
    recommended_by: null,
    returned_note: null,
    decided_by: null,
    decided_at: null,
    can_decide: false,
    dispute_summary: null,
    actions: [],
    ...extra,
  };
}

const show = (value = invoice(), canUpdate = true, canApprove = false) =>
  render(
    <InvoiceReview
      invoice={value}
      canUpdate={canUpdate}
      canApprove={canApprove}
      reload={vi.fn()}
      onDelete={vi.fn()}
    />,
  );

const button = (name: string | RegExp) => screen.getByRole<HTMLButtonElement>("button", { name });

describe("InvoiceReview", () => {
  it("shows billed, expected and difference per shipment", () => {
    show();
    expect(screen.getByRole("link", { name: "REF-1" })).toBeDefined();
    const figures = screen.getByTestId("figures-s1").textContent;
    expect(figures).toContain("Billed USD 600.00");
    expect(figures).toContain("Expected USD 500.00");
    expect(figures).toContain("Difference USD 100.00");
    expect(screen.getByText(flag.message)).toBeDefined();
  });

  it("disables recommending until every flag is judged", () => {
    show();
    expect(button("Recommend approval").disabled).toBe(true);
    expect(button("Recommend dispute").disabled).toBe(true);
    cleanup();
    show(invoice({ flags: [{ ...flag, judgement: "valid" }] }));
    expect(button("Recommend dispute").disabled).toBe(false);
    expect(button("Valid").getAttribute("aria-pressed")).toBe("true");
  });

  it("tells an approver who worked on it why they cannot decide", () => {
    show(invoice({ status: "recommended", recommendation: "approve" }), false, true);
    expect(screen.getByText(/has not worked on this invoice/)).toBeDefined();
    expect(screen.queryByRole("button", { name: "Approve" })).toBeNull();
    cleanup();
    const free = invoice({ status: "recommended", recommendation: "dispute", can_decide: true });
    show(free, false, true);
    expect(button("Confirm dispute").disabled).toBe(false);
    expect(button("Send back").disabled).toBe(true);
  });

  it("offers correcting, rechecking and deleting while open", () => {
    show();
    for (const name of ["Recheck", "Delete", "Correct the figures", "Change shipment"]) {
      expect(button(name)).toBeDefined();
    }
  });

  it("has no editing controls once decided", () => {
    show(
      invoice({
        status: "disputed",
        decided_by: "Ada",
        dispute_summary: "Invoice NTC-1 is disputed.",
        flags: [{ ...flag, judgement: "valid" }],
      }),
      true,
      true,
    );
    for (const name of ["Valid", "Recheck", "Delete", "Correct the figures", /Recommend/]) {
      expect(screen.queryByRole("button", { name })).toBeNull();
    }
    expect(screen.getByText("Invoice NTC-1 is disputed.")).toBeDefined();
    expect(button("Copy")).toBeDefined();
    expect(screen.getByRole("link", { name: "Download" })).toBeDefined();
  });
});

/** Every request is accepted; returns what was posted. */
function accepting() {
  const posted: Record<string, unknown>[] = [];
  vi.stubGlobal("fetch", async (_url: string, init: RequestInit) => {
    posted.push(JSON.parse(init.body as string));
    return new Response("{}", { status: 200 });
  });
  return posted;
}

const judged = { ...flag, judgement: "valid", note: "seen" };
const noteBox = () => screen.getByRole<HTMLInputElement>("textbox", { name: /^Note on/ });
const type = (value: string) => fireEvent.change(noteBox(), { target: { value } });
const element = (value: Schemas["InvoiceDetail"]) => (
  <InvoiceReview invoice={value} canUpdate canApprove={false} reload={vi.fn()} onDelete={vi.fn()} />
);

describe("notes on flags", () => {
  it("saves a changed note on a judged flag, and blocks recommending until then", async () => {
    const posted = accepting();
    show(invoice({ flags: [judged] }));
    expect(screen.queryByRole("button", { name: "Save note" })).toBeNull();
    type("carrier admits it");
    expect(button("Recommend dispute").disabled).toBe(true);
    expect(screen.getByText(/Save your note/)).toBeDefined();
    fireEvent.click(button("Save note"));
    await waitFor(() => expect(posted).toHaveLength(1));
    expect(posted[0]).toEqual({ review_version: 2, judgement: "valid", note: "carrier admits it" });
  });

  it("holds the buttons until the reloaded invoice arrives", async () => {
    accepting();
    const page = show(invoice({ flags: [judged] }));
    fireEvent.click(button("Invalid"));
    await waitFor(() => expect(screen.getByRole("status")).toBeDefined());
    expect(button("Valid").disabled).toBe(true);
    expect(button("Recommend dispute").disabled).toBe(true);
    page.rerender(
      element(invoice({ review_version: 3, flags: [{ ...judged, judgement: "invalid" }] })),
    );
    expect(button("Valid").disabled).toBe(false);
  });

  it("shows the latest saved note unless one is being typed", () => {
    const page = show(invoice({ flags: [judged] }));
    page.rerender(element(invoice({ flags: [{ ...judged, id: "f2", note: "theirs" }] })));
    expect(noteBox().value).toBe("theirs");
    type("mine");
    page.rerender(element(invoice({ flags: [{ ...judged, id: "f3", note: "theirs" }] })));
    expect(noteBox().value).toBe("mine");
  });
});

describe("history", () => {
  it("shows who recommended, why, and what each person did", () => {
    show(
      invoice({
        status: "approved",
        decided_by: "Ada",
        recommendation: "approve",
        recommendation_note: "agreed by phone",
        recommended_by: "Bo",
        flags: [judged],
        changes: [
          {
            path: "invoice_number",
            old: "NTC-0",
            new: "NTC-1",
            by: "Cy",
            at: "2026-03-02T10:00:00Z",
          },
        ],
        actions: [{ action: "returned", by: "Di", note: "check weight", at: "2026-03-03T10:00:00Z" }],
      }),
    );
    expect(screen.getByText(/Bo recommended approval: agreed by phone/)).toBeDefined();
    expect(screen.getByText("Change history")).toBeDefined();
    expect(screen.getByRole("cell", { name: "Cy" })).toBeDefined();
    expect(screen.getByText("Review history")).toBeDefined();
    expect(screen.getByRole("cell", { name: "Sent back" })).toBeDefined();
    expect(screen.getByRole("cell", { name: "check weight" })).toBeDefined();
  });
});
