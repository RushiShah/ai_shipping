import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { DocumentForm } from "./document-form";
import type { Schemas } from "@/lib/me";

afterEach(cleanup);

function doc(extra: Partial<Schemas["DocumentDetail"]> = {}): Schemas["DocumentDetail"] {
  return {
    id: "d1",
    set_id: "s1",
    project_id: "p1",
    filename: "invoice.pdf",
    content_type: "application/pdf",
    size_bytes: 10,
    status: "needs_review",
    doc_type: "commercial_invoice",
    error: null,
    uploaded_at: "2026-03-01T10:00:00Z",
    version: 2,
    data: { invoice_number: "INV-1", total_value: "100.00", currency: null, items: [] },
    confidence: { total_value: 0.5 },
    pages: { invoice_number: 1 },
    checked: [],
    missing: [],
    unchecked: [],
    changes: [],
    simulated: true,
    ...extra,
  };
}

const confirm = () => screen.getByRole<HTMLButtonElement>("button", { name: "Confirm" });
const show = (document = doc(), canEdit = true) =>
  render(<DocumentForm document={document} canEdit={canEdit} onSaved={vi.fn()} />);

describe("DocumentForm", () => {
  it("marks low-confidence and missing fields and disables Confirm until resolved", () => {
    show(doc({ missing: ["currency", "items"], unchecked: ["total_value"] }));
    expect(screen.getByRole("checkbox", { name: "Checked: Total value" })).toBeDefined();
    expect(screen.getByText("Check this")).toBeDefined();
    expect(screen.getAllByText("Missing")).toHaveLength(2);
    expect(confirm().disabled).toBe(true);
  });

  it("allows Confirm when nothing is outstanding, but not with unsaved changes", () => {
    show();
    expect(confirm().disabled).toBe(false);
    fireEvent.change(screen.getByRole("textbox", { name: "Invoice number" }), {
      target: { value: "INV-2" },
    });
    expect(confirm().disabled).toBe(true);
  });

  it("shows the page a value came from", () => {
    show();
    expect(screen.getByText("Page 1")).toBeDefined();
  });

  it("offers no editing without permission", () => {
    show(doc(), false);
    expect(screen.queryByRole("button", { name: "Save" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Confirm" })).toBeNull();
    const field = screen.getByRole<HTMLInputElement>("textbox", { name: "Invoice number" });
    expect(field.disabled).toBe(true);
  });

  it("offers a freight charge the invoice's shipment sections", () => {
    show(
      doc({
        doc_type: "freight_invoice",
        data: {
          shipments: [{ id: "s1", tracking_number: "NTC1" }],
          charges: [{ id: "c1", shipment: "s1", name: "Freight", amount: "1", kind: "freight" }],
        },
      }),
    );
    const select = screen.getByRole<HTMLSelectElement>("combobox", { name: "Charge 1 shipment" });
    expect([...select.options].map((o) => o.text)).toEqual(["None", "Shipment 1 (NTC1)"]);
    expect(select.value).toBe("s1");
  });
});
