import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { BasicFields } from "./shipment-fields";

vi.mock("@/lib/session", () => ({ useSession: () => ({ can: () => true }) }));
vi.mock("@/lib/use-load", () => ({
  useLoad: (path: string) => ({
    loading: false,
    data:
      path === "/carriers"
        ? {
            items: [
              {
                id: "c",
                name: "Blue",
                is_active: true,
                services: [
                  { id: "on", name: "Road", is_active: true },
                  { id: "off", name: "Retired", is_active: false },
                ],
              },
            ],
          }
        : { items: [] },
  }),
}));

afterEach(cleanup);

const offered = () =>
  [...screen.getByLabelText(/^Carrier service/).querySelectorAll("option")].map(
    (o) => o.textContent,
  );

describe("Carrier service choice", () => {
  it("does not offer a deactivated service", () => {
    render(<BasicFields values={{ carrier_id: "c" }} />);
    expect(offered()).toEqual(["Not chosen", "Road"]);
  });

  it("keeps the deactivated service a shipment already has", () => {
    render(<BasicFields values={{ carrier_id: "c", carrier_service_id: "off" }} />);
    expect(offered()).toEqual(["Not chosen", "Road", "Retired (inactive)"]);
  });
});
