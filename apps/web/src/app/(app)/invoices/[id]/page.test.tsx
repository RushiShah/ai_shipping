import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import InvoicePage from "./page";

const loaded = vi.hoisted(() => ({ invoice: {} as Record<string, unknown> }));

vi.mock("next/navigation", () => ({
  useParams: () => ({ id: "i1" }),
  useRouter: () => ({ push: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
}));
vi.mock("@/lib/session", () => ({ useSession: () => ({ can: () => true }) }));
vi.mock("@/lib/use-load", () => ({
  useLoad: (path: string) => ({
    data:
      path === "/carriers"
        ? {
            items: [
              { id: "a", name: "Acme" },
              { id: "n", name: "Northwind" },
            ],
          }
        : loaded.invoice,
    reload: () => {},
  }),
}));
vi.mock("@/components/document-form", () => ({
  DocumentForm: ({ confirmBody }: { confirmBody: object }) => (
    <output data-testid="confirm-body">{JSON.stringify(confirmBody)}</output>
  ),
}));
vi.mock("@/components/document-preview", () => ({ DocumentPreview: () => null }));
vi.mock("@/components/invoice-review", () => ({ InvoiceReview: () => <p>review</p> }));

afterEach(cleanup);

const waiting = (version: number, carrier: object | null = null) => ({
  id: "i1",
  filename: "bill.pdf",
  content_type: "application/pdf",
  status: "needs_review",
  error: null,
  version,
  data: {},
  carrier,
  invoice_number: null,
});

const select = () => screen.getByRole<HTMLSelectElement>("combobox", { name: "Carrier" });
const sent = () => screen.getByTestId("confirm-body").textContent;
const choose = (value: string) => fireEvent.change(select(), { target: { value } });

describe("InvoicePage, before confirming", () => {
  it("keeps the chosen carrier when a saved change reloads the invoice", () => {
    loaded.invoice = waiting(1);
    const page = render(<InvoicePage />);
    choose("a");
    loaded.invoice = waiting(2);
    page.rerender(<InvoicePage />);
    expect(select().value).toBe("a");
    expect(sent()).toBe('{"carrier_id":"a"}');
  });

  it("sends no carrier of its own for an invoice confirmed before", () => {
    loaded.invoice = waiting(3, { id: "n", name: "Northwind" });
    render(<InvoicePage />);
    expect(select().value).toBe("");
    expect(sent()).toBe("{}");
    expect(select().options[0].textContent).toContain("Keep Northwind");
  });

  it("forgets the choice once the invoice is confirmed", () => {
    loaded.invoice = waiting(1);
    const page = render(<InvoicePage />);
    choose("a");
    loaded.invoice = { ...waiting(2), status: "in_review" };
    page.rerender(<InvoicePage />);
    loaded.invoice = waiting(3);
    page.rerender(<InvoicePage />);
    expect(select().value).toBe("");
  });
});
