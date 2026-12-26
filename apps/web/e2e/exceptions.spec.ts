import { expect, test, type Page } from "@playwright/test";

const PASSWORD = process.env.DEMO_PASSWORD ?? "DemoPass!2026";

async function signIn(page: Page, email: string) {
  await page.goto("/login");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill(PASSWORD);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("heading", { name: "Control Tower" })).toBeVisible();
}

test("an exception is investigated, an action asked for and approved by someone else", async ({
  browser,
}) => {
  const message = `We are on it ${Date.now()}`;
  const operator = await (await browser.newContext()).newPage();
  await signIn(operator, "operator@northwind.example");
  await operator.getByRole("link", { name: "Exceptions", exact: true }).click();
  await operator.getByRole("button", { name: "Check records for problems" }).click();
  await expect(operator.getByRole("status").getByText("Records checked")).toBeVisible();
  await operator.getByRole("combobox", { name: /^Kind(?! of)/ }).selectOption("delivery_delay");
  await operator.getByRole("table").getByRole("link").first().click();
  await operator.getByRole("button", { name: "Investigate" }).click();
  // Escalating, because the demo data already has a customer message waiting.
  await operator.getByRole("button", { name: "Escalate" }).click();
  await operator.getByRole("textbox", { name: "Reason" }).fill(message);
  await operator.getByRole("button", { name: "Preview" }).click();
  await expect(operator.getByRole("list", { name: "What would happen" })).toContainText("escalated");
  await operator.getByRole("button", { name: "Ask for approval" }).click();
  await expect(operator.getByRole("link", { name: "See it in approvals" })).toBeVisible();

  const manager = await (await browser.newContext()).newPage();
  await signIn(manager, "ops_manager@northwind.example");
  await manager.getByRole("link", { name: "Approvals" }).click();
  const card = manager.getByRole("article").filter({ hasText: message });
  await card.getByRole("button", { name: "Approve" }).click();
  await expect(card).toHaveCount(0);
  await manager.getByLabel("Show").selectOption("executed");
  await expect(manager.getByRole("article").filter({ hasText: message })).toBeVisible();
});
