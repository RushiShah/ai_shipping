import { expect, test, type Page } from "@playwright/test";

const PASSWORD = process.env.DEMO_PASSWORD ?? "DemoPass!2026";

async function signIn(page: Page, email: string) {
  await page.goto("/login");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill(PASSWORD);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("heading", { name: "Control Tower" })).toBeVisible();
}

async function openCarrier(page: Page, name: string) {
  await page.getByRole("link", { name: "Carriers", exact: true }).click();
  await page.getByRole("link", { name, exact: true }).click();
  await expect(page.getByRole("heading", { name: "Rate cards" })).toBeVisible();
}

test("an administrator adds a rate card", async ({ page }) => {
  await signIn(page, "org_admin@northwind.example");
  await openCarrier(page, "Northstar Road");
  const cards = page.getByRole("region", { name: "Rate cards" });
  await cards.getByText("Add a rate card").click();
  await cards.getByLabel("Service").selectOption({ label: "Full Truck" });
  await cards.getByLabel("From country (2 letters)").fill("fr");
  await cards.getByLabel("To country (2 letters)").fill("es");
  await cards.getByLabel("Valid from").fill("2026-01-01");
  await cards.getByLabel("Valid to").fill("2027-12-31");
  await cards.getByLabel("Minimum charge").fill("75");
  await cards.getByLabel("Band 1: price per kg").fill("1.25");
  await cards.getByRole("button", { name: "Add rate card" }).click();
  await expect(cards.getByText("Full Truck: FR → ES")).toBeVisible();
  await expect(cards.getByText("Demo rates").first()).toBeVisible();
});

test("open the shipments behind a figure, then compare from one of them", async ({ page }) => {
  await signIn(page, "ops_manager@northwind.example");
  await page.getByRole("link", { name: "Carrier performance" }).click();
  await page.getByLabel("From country").fill("IN");
  await page.getByLabel("To country").fill("AE");
  await page.getByLabel("Mode").selectOption("parcel");
  await page.getByRole("button", { name: "Apply" }).click();

  const figure = page.getByRole("button", { name: /^On-time for .*%, show \d+ shipments$/ }).first();
  const count = Number((await figure.getAttribute("aria-label"))!.match(/show (\d+)/)![1]);
  await figure.click();
  const behind = page.getByRole("region", { name: "Shipments behind the figure" });
  await expect(behind.getByText(`${count} records`)).toBeVisible();
  await behind.getByRole("link").first().click();

  await expect(page.getByText(/Expected from rate card:/)).toBeVisible();
  await expect(page.getByText("Demo rates")).toBeVisible();
  await page.getByRole("link", { name: "Compare carriers" }).last().click();
  await expect(page.getByText(/For shipment/)).toBeVisible();
  await page.getByRole("button", { name: "Compare", exact: true }).click();

  const why = page.getByRole("list", { name: "Why" });
  await expect(why).toContainText("Cheapest at USD");
  await expect(page.getByRole("row").nth(1)).toContainText("Suggested");
});

test("a viewer sees rates but cannot change them", async ({ page }) => {
  await signIn(page, "viewer@northwind.example");
  await openCarrier(page, "Northstar Road");
  const cards = page.getByRole("region", { name: "Rate cards" });
  await expect(cards.getByText(/Ground Parcel: IN → AE/)).toBeVisible();
  await expect(cards.getByRole("button")).toHaveCount(0);
  await expect(cards.getByText("Add a rate card")).toHaveCount(0);
});
