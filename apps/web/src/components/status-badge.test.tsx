import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import { FlagBadges, StatusBadge } from "./status-badge";

afterEach(cleanup);

describe("status and flags together", () => {
  it("does not say Delayed twice", () => {
    render(
      <>
        <StatusBadge status="delayed" />
        <FlagBadges status="delayed" delayed atRisk={false} />
      </>,
    );
    expect(screen.getAllByText("Delayed")).toHaveLength(1);
  });

  it("still flags an overdue shipment whose status is something else", () => {
    render(<FlagBadges status="in_transit" delayed atRisk={false} />);
    expect(screen.getByText("Delayed")).toBeTruthy();
  });

  it("shows No recent update separately from Delayed", () => {
    render(<FlagBadges status="in_transit" delayed={false} atRisk={false} stale />);
    expect(screen.getByText("No recent update")).toBeTruthy();
    expect(screen.queryByText("Delayed")).toBeNull();
  });
});
