import { expect, test, type Page } from "@playwright/test";
import path from "node:path";

const PASSWORD = process.env.DEMO_PASSWORD ?? "DemoPass!2026";
const sample = (name: string) => path.join(__dirname, "../../../samples/documents", name);

async function signIn(page: Page, email: string) {
  await page.goto("/login");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill(PASSWORD);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("heading", { name: "Control Tower" })).toBeVisible();
}

test("finance checks an invoice and an admin decides", async ({ page, browser }) => {
  await signIn(page, "finance@northwind.example");
  await page.getByRole("link", { name: "Freight invoices" }).click();
  await page.getByLabel("Carrier invoice").setInputFiles(sample("freight-invoice-problems.pdf"));
  await page.getByRole("button", { name: "Upload" }).click();
  await page.getByRole("button", { name: "Confirm", exact: true }).click();

  await expect(page.getByRole("heading", { name: "Invoice NTC-2002" })).toBeVisible();
  await expect(page.getByText("6 flags")).toBeVisible();
  await expect(page.getByText("Simulated reading")).toBeVisible();
  await expect(page.getByRole("button", { name: "Recommend dispute" })).toBeDisabled();

  const valid = page.getByRole("button", { name: "Valid", exact: true });
  await expect(valid).toHaveCount(6);
  for (let i = 0; i < 6; i++) {
    await valid.nth(i).click();
    await expect(valid.nth(i)).toHaveAttribute("aria-pressed", "true");
  }
  await page.getByLabel("Note for the approver").fill("Billed above our agreement");
  await page.getByRole("button", { name: "Recommend dispute" }).click();
  await expect(page.getByText("recommends a dispute")).toBeVisible();
  await expect(page.getByRole("button", { name: "Confirm dispute" })).toHaveCount(0);

  const address = page.url();
  const admin = await (await browser.newContext()).newPage();
  await signIn(admin, "org_admin@northwind.example");
  await admin.goto(address);
  await admin.getByRole("button", { name: "Confirm dispute" }).click();
  await expect(admin.getByText("Disputed by")).toBeVisible();
  await expect(admin.getByRole("heading", { name: "For the carrier" })).toBeVisible();
  await expect(admin.getByRole("button", { name: "Recheck" })).toHaveCount(0);
});
