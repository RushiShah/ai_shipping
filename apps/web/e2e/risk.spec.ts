import { expect, test, type Page } from "@playwright/test";

const PASSWORD = process.env.DEMO_PASSWORD ?? "DemoPass!2026";

async function signIn(page: Page, email: string) {
  await page.goto("/login");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill(PASSWORD);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("heading", { name: "Control Tower" })).toBeVisible();
}

test("simulate, open a finding and follow its evidence", async ({ page }) => {
  await signIn(page, "org_admin@northwind.example");
  await page.getByRole("button", { name: "Simulate tracking events" }).click();
  await expect(page.getByText(/simulated events added/)).toBeVisible();

  await page.getByRole("link", { name: "Delay risk" }).click();
  await page.getByLabel("Only shipments with no recent update").check();
  const row = page.getByRole("row").nth(1);
  await expect(row).toContainText("No recent update");
  await row.getByRole("link").first().click();

  const reasons = page.getByRole("list", { name: "Reasons" });
  const quiet = reasons.getByRole("listitem").filter({ hasText: "No tracking update" });
  await quiet.getByRole("link", { name: "See evidence" }).click();
  await expect(page).toHaveURL(/#event-/);
  await expect(page.locator(`[id="${new URL(page.url()).hash.slice(1)}"]`)).toBeVisible();
});

test("a viewer sees risk but cannot change stale limits", async ({ page }) => {
  await signIn(page, "viewer@northwind.example");
  await page.getByRole("link", { name: "Delay risk" }).click();
  await expect(page.getByRole("heading", { name: "Warning record" })).toBeVisible();
  await expect(page.getByRole("link", { name: "Organization" })).toHaveCount(0);
});
