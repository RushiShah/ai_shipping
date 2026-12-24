import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { Figure, percent } from "./figure";

afterEach(cleanup);

describe("Figure", () => {
  it("reads Not enough data with the count", () => {
    render(
      <Figure figure={{ value: null, count: 7, previous: 0.9 }} title="On-time for A" format={percent} onOpen={() => {}} />,
    );
    expect(screen.getByRole("button").textContent).toContain("Not enough data");
    expect(screen.getByText("7 shipments")).toBeTruthy();
    expect(screen.queryByText(/from/)).toBeNull();
  });

  it("says how it changed and opens the shipments behind it", () => {
    const onOpen = vi.fn();
    render(
      <Figure figure={{ value: 0.78, count: 41, previous: 0.91 }} title="On-time for A" format={percent} onOpen={onOpen} />,
    );
    expect(screen.getByText("fell from 91%")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "On-time for A: 78%, show 41 shipments" }));
    expect(onOpen).toHaveBeenCalled();
  });
});
