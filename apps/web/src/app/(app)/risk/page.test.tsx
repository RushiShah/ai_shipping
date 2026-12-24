import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import RiskPage from "./page";

vi.mock("@/components/require", () => ({
  Require: ({ children }: { children: React.ReactNode }) => children,
}));
vi.mock("@/lib/use-load", () => ({
  useLoad: (path: string) => ({
    data:
      path === "/risk"
        ? { items: [], total: 0, page: 1, page_size: 50 }
        : { warned: 0, warned_late: 0, late: 0, late_unwarned: 0, median_notice_days: null },
    reload: () => {},
  }),
}));

afterEach(cleanup);

describe("Delay risk page", () => {
  it("offers only the levels that can be listed", () => {
    render(<RiskPage />);
    const options = [...screen.getByLabelText("Risk level").querySelectorAll("option")];
    expect(options.map((o) => o.textContent)).toEqual(["Any", "High", "Medium"]);
  });

  it("says when it is the filter that leaves nothing to show", () => {
    render(<RiskPage />);
    expect(screen.getByText("No shipments need attention.")).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Risk level"), { target: { value: "high" } });
    expect(screen.getByText("No shipments match these filters.")).toBeTruthy();
  });
});
