import { expect, test, type Page } from "@playwright/test";

const PASSWORD = process.env.DEMO_PASSWORD ?? "DemoPass!2026";

async function signIn(page: Page, email: string) {
  await page.goto("/login");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill(PASSWORD);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("heading", { name: "Control Tower" })).toBeVisible();
}

test("compliance, a report download, a procedure search and the automation switch", async ({
  page,
}) => {
  await signIn(page, "org_admin@northwind.example");

  await page.getByRole("link", { name: "Compliance", exact: true }).click();
  await page.getByRole("table").getByRole("link").first().click();
  await expect(page.getByRole("heading", { name: /^Compliance:/ })).toBeVisible();
  await page.getByRole("textbox", { name: "Review note" }).fill("Waiting for paperwork");
  await page.getByRole("button", { name: "Record review" }).click();
  await expect(page.getByText(/Needs attention by .*Waiting for paperwork/)).toBeVisible();

  await page.getByRole("link", { name: "Reports" }).click();
  await expect(page.getByRole("list", { name: "Summary" })).toContainText("shipments.");
  const download = page.waitForEvent("download");
  await page.getByRole("link", { name: "Download PDF" }).click();
  expect((await download).suggestedFilename()).toMatch(/^shipments-.*\.pdf$/);

  await page.getByRole("link", { name: "Procedures" }).click();
  await page.getByRole("textbox", { name: "Search procedures" }).fill("customs hold");
  await page.getByRole("button", { name: "Search" }).click();
  await page.getByRole("list", { name: "Results" }).getByRole("link", { name: "Customs holds" }).click();
  await expect(page.getByRole("heading", { name: "Customs holds" })).toBeVisible();

  await page.getByRole("link", { name: "Automation" }).click();
  await page.getByRole("button", { name: "Turn on" }).click();
  await expect(page.getByRole("button", { name: "Turn off" })).toBeVisible();
  await page.getByRole("button", { name: "Turn off" }).click();
  await expect(page.getByRole("button", { name: "Turn on" })).toBeVisible();
});
