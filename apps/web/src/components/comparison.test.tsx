import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import type { Schemas } from "@/lib/me";
import { Comparison } from "./comparison";

afterEach(cleanup);

const option: Schemas["CompareOption"] = {
  service_id: "a",
  carrier_id: "c",
  carrier_name: "Northstar",
  service_name: "Road",
  total: "694.00",
  currency: "USD",
  lines: [{ code: "freight", label: "Freight", amount: "694.00" }],
  chargeable_kg: "100.000",
  transit_days: 3,
  on_time: 0.88,
  on_time_count: 42,
  meets_date: true,
  has_rate: true,
  is_demo: true,
};
const result: Schemas["CompareOut"] = {
  priority: "cost",
  origin_country: "IN",
  destination_country: "AE",
  mode: "road",
  pickup_date: "2026-03-01",
  suggested: "a",
  explanation: ["Cheapest at USD 694.00: Northstar Road.", "No rate on file: Other Road."],
  demo_rates: true,
  options: [
    option,
    { ...option, service_id: "b", carrier_name: "Other", total: null, currency: null, lines: [], on_time: null, on_time_count: 4, meets_date: false, is_demo: false, has_rate: false },
    { ...option, service_id: "c", carrier_name: "Empty", total: null, currency: null, lines: [], is_demo: false },
  ],
};

describe("Comparison", () => {
  it("marks the suggested option and shows the reasons", () => {
    render(<Comparison result={result} />);
    const [, first, second] = screen.getAllByRole("row");
    expect(within(first).getByText("Suggested")).toBeTruthy();
    expect(within(first).getByText("88% of 42")).toBeTruthy();
    expect(within(second).queryByText("Suggested")).toBeNull();
    expect(within(second).getByText("No rate on file")).toBeTruthy();
    expect(within(second).getByText("Not enough data (4)")).toBeTruthy();
    expect(screen.getByRole("list", { name: "Why" }).children).toHaveLength(2);
    expect(screen.getByText("Demo rates")).toBeTruthy();
    expect(within(screen.getAllByRole("row")[3]).getByText("Not priced")).toBeTruthy();
  });
});
