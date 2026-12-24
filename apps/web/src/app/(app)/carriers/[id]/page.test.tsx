import { cleanup, render, screen } from "@testing-library/react";
import { useState } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";

import CarrierPage from "./page";

let services = [{ id: "a", name: "Road", mode: "road", is_active: true }];

vi.mock("next/navigation", () => ({ useParams: () => ({ id: "c" }) }));
vi.mock("@/lib/session", () => ({ useSession: () => ({ can: () => true }) }));
vi.mock("@/components/require", () => ({
  Require: ({ children }: { children: React.ReactNode }) => children,
}));
vi.mock("@/components/rate-cards", () => ({
  // Like the real list, it keeps what it loaded when it first appeared.
  RateCards: ({ carrier }: { carrier: { services: unknown[] } }) => {
    const [loaded] = useState(carrier.services.length);
    return <p>cards for {loaded}</p>;
  },
}));
vi.mock("@/lib/use-load", () => ({
  useLoad: () => ({
    data: { id: "c", name: "Blue", code: "BLU", modes: ["road"], is_active: true, services },
    reload: () => {},
  }),
}));

afterEach(cleanup);

describe("Carrier page", () => {
  it("reloads the rate cards when a service is removed with its cards", () => {
    const page = render(<CarrierPage />);
    expect(screen.getByText("cards for 1")).toBeTruthy();
    services = [];
    page.rerender(<CarrierPage />);
    expect(screen.getByText("cards for 0")).toBeTruthy();
  });
});
