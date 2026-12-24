import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import type { Schemas } from "@/lib/me";
import { RiskCard } from "./risk-card";

afterEach(cleanup);

const risk: Schemas["RiskOut"] = {
  level: "high",
  score: 70,
  confidence: "medium",
  checked_at: "2026-03-02T12:00:00Z",
  factors: [
    {
      code: "overdue_step",
      points: 40,
      text: "Halfway was due 28 Feb and has not been reported (2 days overdue)",
      evidence: { step: "halfway", due: "2026-02-28" },
    },
    { code: "stale", points: 30, text: "No tracking update for 3 days", evidence: { event_id: "e1" } },
    { code: "carrier_record", points: 10, text: "This carrier delivered on time 1 of 10", evidence: {} },
  ],
  window_from: "2026-03-06",
  window_to: "2026-03-08",
  basis: {},
};

describe("RiskCard", () => {
  it("lists every reason and links each to its evidence", () => {
    render(<RiskCard risk={risk} assessments={[]} />);
    expect(screen.getByText("High risk")).toBeTruthy();
    expect(screen.getByRole("list", { name: "Reasons" }).children).toHaveLength(3);
    const links = screen.getAllByRole("link", { name: "See evidence" });
    expect(links.map((a) => a.getAttribute("href"))).toEqual(["#step-halfway", "#event-e1"]);
  });

  it("labels the arrival window as an estimate and omits it when absent", () => {
    render(<RiskCard risk={risk} assessments={[]} />);
    expect(screen.getByText(/Possible arrival .* Estimate, not a carrier commitment\./)).toBeTruthy();
    cleanup();
    render(<RiskCard risk={{ ...risk, window_from: null, window_to: null }} assessments={[]} />);
    expect(screen.queryByText(/Possible arrival/)).toBeNull();
  });

  it("says so when a shipment has no current risk", () => {
    render(<RiskCard risk={null} assessments={[]} />);
    expect(screen.getByText("No current risk assessment.")).toBeTruthy();
  });

  it("keeps earlier findings", () => {
    const past = { ...risk, level: "medium" as const, assessed_at: risk.checked_at, trigger: "sweep" };
    render(<RiskCard risk={null} assessments={[past]} />);
    expect(screen.getByRole("list", { name: "Earlier findings" }).textContent).toContain("Medium");
  });
});
