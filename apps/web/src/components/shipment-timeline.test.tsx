import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import type { Schemas } from "@/lib/me";
import { ShipmentTimeline } from "./shipment-timeline";

afterEach(cleanup);

const event: Schemas["EventOut"] = {
  id: "e1",
  event_time: "2026-03-01T09:00:00Z",
  received_at: "2026-03-01T11:00:00Z",
  code: "picked_up",
  description: "",
  city: "Pune",
  country: "IN",
  source: "simulator",
  applied: true,
};
const steps: Schemas["StepOut"][] = [
  { code: "picked_up", due: "2026-03-01", met_at: event.event_time, state: "done" },
  { code: "halfway", due: "2026-03-03", met_at: null, state: "missed" },
  { code: "delivered", due: "2026-03-06", met_at: null, state: "due" },
];

const items = () => within(screen.getByRole("list", { name: "Timeline" })).getAllByRole("listitem");

describe("ShipmentTimeline", () => {
  it("shows expected steps in order among events, marked done, due or missed", () => {
    render(<ShipmentTimeline events={[event]} steps={steps} />);
    // Newest first. A met step is already shown by its event.
    expect(items().map((i) => i.id)).toEqual(["step-delivered", "step-halfway", "event-e1"]);
    expect(items()[0].textContent).toContain("Due");
    expect(items()[1].textContent).toContain("Missed");
    expect(items()[2].textContent).toContain("Expected pickup: done");
    expect(items()[2].querySelector("#step-picked_up")).toBeTruthy();
  });

  it("shows each event's received time and source", () => {
    render(<ShipmentTimeline events={[event]} steps={[]} />);
    expect(items()[0].textContent).toContain("Received");
    expect(items()[0].textContent).toContain("Simulator");
  });

  it("says when there is nothing to show", () => {
    render(<ShipmentTimeline events={[]} steps={[]} />);
    expect(screen.getByText("No events yet.")).toBeTruthy();
  });
});
