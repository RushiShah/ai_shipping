import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import { redirectFor, type Me } from "@/lib/me";
import { AppShell } from "./app-shell";

const me: Me = {
  user: { id: "u", email: "a@b.co", full_name: "Asha", must_change_password: false },
  organizations: [{ id: "o", name: "Northwind" }],
  organization: { id: "o", name: "Northwind" },
  permissions: ["shipments:view"],
  all_projects: true,
  is_demo: false,
  csrf_token: "c",
};

const shell = (value: Me) =>
  render(
    <AppShell me={value} pathname="/" onLogout={() => {}}>
      content
    </AppShell>,
  );

afterEach(cleanup);

describe("AppShell", () => {
  it("hides Administration without permission", () => {
    shell(me);
    expect(screen.queryByRole("link", { name: "Users" })).toBeNull();
    expect(screen.queryByText("Administration")).toBeNull();
  });

  it("shows only the administration links the role allows", () => {
    shell({ ...me, permissions: ["audit:view"] });
    expect(screen.getByRole("link", { name: "Audit log" })).toBeTruthy();
    expect(screen.queryByRole("link", { name: "Users" })).toBeNull();
  });

  it("marks only the carrier screen being viewed as current", () => {
    render(
      <AppShell
        me={{ ...me, permissions: ["carriers:view", "shipments:view"] }}
        pathname="/carriers/performance"
        onLogout={() => {}}
      >
        content
      </AppShell>,
    );
    const current = screen.getAllByRole("link").filter((a) => a.getAttribute("aria-current"));
    expect(current.map((a) => a.textContent)).toEqual(["Carrier performance"]);
    expect(screen.getByRole("link", { name: "Compare carriers" })).toBeTruthy();
  });

  it("labels demo data for a demo organization only", () => {
    shell({ ...me, is_demo: true });
    expect(screen.getByText("Demo data")).toBeTruthy();
    cleanup();
    shell(me);
    expect(screen.queryByText("Demo data")).toBeNull();
  });
});

describe("redirectFor", () => {
  it("sends a temporary password to the change screen first", () => {
    const temporary = { ...me, user: { ...me.user, must_change_password: true } };
    expect(redirectFor(temporary)).toBe("/change-password");
  });

  it("asks for an organization when none is chosen", () => {
    expect(redirectFor({ ...me, organization: null })).toBe("/select-organization");
  });

  it("lets a complete session through", () => {
    expect(redirectFor(me)).toBeNull();
  });

  it("offers freight invoices only to members with access to all projects", () => {
    const finance = { ...me, permissions: ["invoices:view"] };
    shell(finance);
    expect(screen.getByRole("link", { name: "Freight invoices" })).toBeDefined();
    cleanup();
    shell({ ...finance, all_projects: false });
    expect(screen.queryByRole("link", { name: "Freight invoices" })).toBeNull();
  });
});
