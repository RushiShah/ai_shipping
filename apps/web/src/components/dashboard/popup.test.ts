import { describe, expect, it } from "vitest";

import { popupContent } from "./popup";

describe("map popup", () => {
  it("treats a shipment reference as text, never as markup", () => {
    const element = popupContent({
      shipment_id: "abc",
      reference: '<img src=x onerror="alert(1)">',
      status: "in_transit",
      city: "Pune",
      lat: 0,
      lng: 0,
    });
    expect(element.querySelector("img")).toBeNull();
    expect(element.textContent).toContain("<img src=x");
    expect(element.textContent).toContain("In transit · Pune");
    expect(element.querySelector("a")?.getAttribute("href")).toBe("/shipments/abc");
  });
});
