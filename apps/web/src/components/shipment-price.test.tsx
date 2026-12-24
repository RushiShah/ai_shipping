import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { Schemas } from "@/lib/me";
import { ShipmentPrice } from "./shipment-price";

afterEach(cleanup);

const price: Schemas["PriceOut"] = {
  id: "p1",
  rate_card_id: "c1",
  priced_on: "2026-03-01",
  created_at: "2026-02-20T10:00:00Z",
  reason: "auto",
  currency: "USD",
  total: "268.80",
  lines: [
    { code: "freight", label: "Freight", amount: "240.00" },
    { code: "surcharge", label: "Fuel (12%)", amount: "28.80" },
  ],
  actual_kg: "100.000",
  volume_kg: "0.000",
  chargeable_kg: "100.000",
  rate_per_kg: "2.40",
  minimum_applied: false,
  missing_dimensions: true,
  is_demo: false,
};
const shipment = { id: "s1", price, price_history: [price], price_missing: null };

describe("ShipmentPrice", () => {
  it("shows each charge line and the chargeable weight", () => {
    render(<ShipmentPrice shipment={shipment} />);
    expect(screen.getByText("Expected from rate card: 268.80 USD")).toBeTruthy();
    const lines = screen.getByRole("list", { name: "Charges" });
    expect(lines.textContent).toContain("Freight: 240.00 USD");
    expect(lines.textContent).toContain("Fuel (12%): 28.80 USD");
    expect(screen.getByText(/Chargeable weight 100 kg .* at 2.40 USD per kg/)).toBeTruthy();
    expect(screen.getByText(/Some packages have no dimensions/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Recalculate" })).toBeNull();
    expect(screen.queryByText("Demo rates")).toBeNull();
  });

  it("says why there is no price", () => {
    const onRecalculate = vi.fn();
    const none = { id: "s1", price: null, price_history: [price], price_missing: "no_rate_card" };
    render(<ShipmentPrice shipment={none} onRecalculate={onRecalculate} />);
    expect(screen.getByText(/No rate card covers this service and route/)).toBeTruthy();
    expect(screen.getByRole("list", { name: "Saved prices" }).textContent).toContain("268.80 USD");
    fireEvent.click(screen.getByRole("button", { name: "Recalculate" }));
    expect(onRecalculate).toHaveBeenCalled();
  });

  it("says when the price is too large to record", () => {
    const huge = { id: "s1", price: null, price_history: [], price_missing: "too_large" };
    render(<ShipmentPrice shipment={huge} />);
    expect(screen.getByText(/too large to record/)).toBeTruthy();
  });

  it("labels demo rates", () => {
    render(<ShipmentPrice shipment={{ ...shipment, price: { ...price, is_demo: true } }} />);
    expect(screen.getByText("Demo rates")).toBeTruthy();
  });
});
