import { describe, expect, it } from "vitest";

import { filtersFromParams, filtersToParams, shipmentsHref } from "./filters";

describe("shipment filters", () => {
  it("round-trips through the URL, including several statuses", () => {
    const filters = { q: "a&b", status: ["booked", "delayed"], mode: "road", flag: "at_risk" };
    expect(filtersFromParams(filtersToParams(filters))).toEqual(filters);
  });

  it("drops empty values and unknown parameters", () => {
    const params = new URLSearchParams("q=&mode=air&page=3&evil=1");
    expect(filtersFromParams(params)).toEqual({ mode: "air" });
  });

  it("builds drill-down links that keep the current filters", () => {
    expect(shipmentsHref({ mode: "air" }, { flag: "delayed" })).toBe(
      "/shipments?mode=air&flag=delayed",
    );
    expect(shipmentsHref({}, {})).toBe("/shipments");
  });

  it("lets a drill-down replace the status filter", () => {
    expect(shipmentsHref({ status: ["booked"] }, { status: ["delivered"] })).toBe(
      "/shipments?status=delivered",
    );
  });
});
