import { expect, test, type Page } from "@playwright/test";

const PASSWORD = process.env.DEMO_PASSWORD ?? "DemoPass!2026";

async function signIn(page: Page, email: string) {
  await page.goto("/login");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill(PASSWORD);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("heading", { name: "Control Tower" })).toBeVisible();
}

async function openFilters(page: Page) {
  await page.getByText("Filters", { exact: true }).click();
}

test("each tile matches the list it links to, with filters kept", async ({ page }) => {
  await signIn(page, "ops_manager@northwind.example");
  await openFilters(page);
  await page.getByRole("combobox", { name: "Mode" }).selectOption("road");
  await page.getByRole("button", { name: "Apply filters" }).click();
  await expect(page).toHaveURL(/mode=road/);
  const tile = page.getByRole("link", { name: /^Delayed\s*\d+/ });
  const value = await tile.getByTestId("tile-value").innerText();
  await tile.click();
  await expect(page).toHaveURL(/mode=road.*flag=delayed/);
  await expect(page.getByText(`${value} records`)).toBeVisible();
});

test("an administrator can simulate events and sees the map and demo label", async ({ page }) => {
  await signIn(page, "org_admin@northwind.example");
  await expect(page.getByText("Demo data", { exact: true })).toBeVisible();
  await expect(page.getByRole("region", { name: "Shipment map" })).toBeVisible();
  await expect(page.locator(".leaflet-overlay-pane path").first()).toBeVisible();
  await page.getByRole("button", { name: "Simulate tracking events" }).click();
  await expect(page.getByText(/simulated events added/)).toBeVisible();
  const recent = page.getByRole("list", { name: "Recent events" });
  await expect(recent.getByRole("listitem").first()).toContainText("Simulated");
});

test("a user without the demo permission has no simulate button", async ({ page }) => {
  await signIn(page, "viewer@northwind.example");
  await expect(page.getByRole("heading", { name: "Shipments by month" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Simulate tracking events" })).toHaveCount(0);
});

test("never shows the previous filter's numbers while new ones load", async ({ page }) => {
  await signIn(page, "ops_manager@northwind.example");
  await expect(page.getByTestId("tile-value").first()).toBeVisible();
  let release = () => {};
  const held = new Promise<void>((resolve) => (release = resolve));
  await page.route(/\/api\/v1\/dashboard\?.*mode=road/, async (route) => {
    await held;
    await route.continue();
  });
  await openFilters(page);
  await page.getByRole("combobox", { name: "Mode" }).selectOption("road");
  await page.getByRole("button", { name: "Apply filters" }).click();
  await expect(page).toHaveURL(/mode=road/);
  await expect(page.getByTestId("tile-value")).toHaveCount(0);
  release();
  await expect(page.getByTestId("tile-value").first()).toBeVisible();
});

test("searching by reference narrows the dashboard", async ({ page }) => {
  await signIn(page, "ops_manager@northwind.example");
  await openFilters(page);
  await page.getByRole("textbox", { name: "Reference or tracking" }).fill("NW-00001");
  await page.getByRole("button", { name: "Apply filters" }).click();
  await expect(page.getByRole("link", { name: /^Total shipments/ })).toContainText("1");
  await expect(page.getByRole("textbox", { name: "Reference or tracking" })).toHaveValue(
    "NW-00001",
  );
});
