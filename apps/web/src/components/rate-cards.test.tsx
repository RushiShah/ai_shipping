import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import type { Schemas } from "@/lib/me";
import { RateCardList } from "./rate-cards";

afterEach(cleanup);

const card: Schemas["RateCardOut"] = {
  id: "c1",
  carrier_id: "c",
  carrier_service_id: "s",
  service_name: "Road",
  origin_country: "IN",
  destination_country: "AE",
  currency: "USD",
  valid_from: "2026-01-01",
  valid_to: "2026-12-31",
  minimum_charge: "80.00",
  divisor: 3000,
  bands: [
    { up_to_kg: "100", per_kg: "2.40" },
    { up_to_kg: null, per_kg: "1.90" },
  ],
  surcharges: [{ name: "Remote", kind: "fixed", value: "25", always: false }],
  used: false,
  last_priced_on: null,
  is_demo: true,
};

const props = { onEnd: () => {}, onDelete: () => {}, busy: false };

describe("RateCardList", () => {
  it("shows the whole card and labels demo rates", () => {
    render(<RateCardList cards={[card]} canEdit {...props} />);
    const text = document.body.textContent;
    expect(text).toContain("Road: IN → AE");
    expect(text).toContain("up to 100 kg 2.40, above that 1.90");
    expect(text).toContain("Remote 25 USD, only if it applies");
    expect(screen.getByText("Demo rates")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Delete" })).toBeTruthy();
  });

  it("hides rate card changes without permission", () => {
    render(<RateCardList cards={[card]} canEdit={false} {...props} />);
    expect(screen.queryByRole("button")).toBeNull();
    expect(screen.queryByLabelText("End date")).toBeNull();
  });

  it("does not offer to delete a card that has priced shipments", () => {
    render(
      <RateCardList cards={[{ ...card, used: true, last_priced_on: "2026-02-01" }]} canEdit {...props} />,
    );
    expect(screen.queryByRole("button", { name: "Delete" })).toBeNull();
    expect(screen.getByRole("button", { name: "Change end date" })).toBeTruthy();
  });
});
