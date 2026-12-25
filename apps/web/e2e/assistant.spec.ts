import { expect, test } from "@playwright/test";

const PASSWORD = process.env.DEMO_PASSWORD ?? "DemoPass!2026";

test("a question is answered from records, with links and a trace", async ({ page }) => {
  await page.goto("/login");
  await page.getByLabel("Email").fill("org_admin@northwind.example");
  await page.getByLabel("Password").fill(PASSWORD);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("heading", { name: "Control Tower" })).toBeVisible();
  await page.getByRole("link", { name: "AI Command Center" }).click();
  await page.getByRole("textbox", { name: "Your question" }).fill("Show delayed shipments");
  await page.getByRole("button", { name: "Ask" }).click();
  const conversation = page.getByRole("list", { name: "Conversation" });
  await expect(conversation.getByText(/delayed shipments\./)).toBeVisible();
  await expect(conversation.getByText("How this was answered")).toBeVisible();
  await conversation.getByRole("link").first().click();
  await expect(page).toHaveURL(/\/shipments\/.+/);
});
