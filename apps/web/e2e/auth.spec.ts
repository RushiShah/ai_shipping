import { expect, test, type Page } from "@playwright/test";

const PASSWORD = process.env.DEMO_PASSWORD ?? "DemoPass!2026";

async function signIn(page: Page, email: string, password = PASSWORD) {
  await page.goto("/login");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill(password);
  await page.getByRole("button", { name: "Sign in" }).click();
}

test("admin creates a user, sees it audited, and the user must change password", async ({
  page,
  browser,
}) => {
  const email = `e2e-${Date.now()}@northwind.example`;
  await signIn(page, "org_admin@northwind.example");
  await expect(page.getByText("Demo data", { exact: true })).toBeVisible();

  await page.getByRole("link", { name: "Users" }).click();
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Full name").fill("End To End");
  await page.getByRole("combobox", { name: "Role", exact: true }).selectOption({ label: "Shipment Operator" });
  await page.getByRole("button", { name: "Add user" }).click();
  const password = await page.getByTestId("temporary-password").innerText();
  await expect(page.getByRole("cell", { name: email })).toBeVisible();

  await page.getByRole("link", { name: "Audit log" }).click();
  await expect(page.getByRole("cell", { name: "create membership" }).first()).toBeVisible();

  const other = await (await browser.newContext()).newPage();
  await signIn(other, email, password);
  await expect(other.getByRole("heading", { name: "Change your password" })).toBeVisible();
  await other.getByLabel("Current or temporary password").fill(password);
  await other.getByLabel("New password", { exact: true }).fill("A-much-longer-pass");
  await other.getByLabel("Repeat new password").fill("A-much-longer-pass");
  await other.getByRole("button", { name: "Change password" }).click();
  await expect(other.getByRole("heading", { name: "Control Tower" })).toBeVisible();
});

test("viewer sees no Administration and is refused the users page", async ({ page }) => {
  await signIn(page, "viewer@northwind.example");
  await expect(page.getByRole("heading", { name: "Control Tower" })).toBeVisible();
  await expect(page.getByRole("link", { name: "Users" })).toHaveCount(0);
  await page.goto("/admin/users");
  await expect(page.getByText("You do not have access to this page.")).toBeVisible();
});

test("signing out ends the session", async ({ page }) => {
  await signIn(page, "viewer@northwind.example");
  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page.getByRole("heading", { name: "Sign in" })).toBeVisible();
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Sign in" })).toBeVisible();
});

test("saving a role's permissions confirms and keeps the role open", async ({ page }) => {
  const name = `E2E role ${Date.now()}`;
  await signIn(page, "org_admin@northwind.example");
  await page.getByRole("link", { name: "Roles" }).click();
  await page.getByLabel("New role name").fill(name);
  await page.getByRole("button", { name: "Create role" }).click();
  const role = page.locator("details").filter({ hasText: name });
  await role.locator("summary").click();
  await role.getByRole("group", { name: "audit" }).getByLabel("view").check();
  await role.getByRole("button", { name: "Save permissions" }).click();
  await expect(role.getByText("1 permissions")).toBeVisible();
  await expect(role.getByText("Saved")).toBeVisible();
});

test("an administrator can limit an existing user to one project", async ({ page }) => {
  await signIn(page, "org_admin@northwind.example");
  await page.getByRole("link", { name: "Users" }).click();
  const row = page.getByRole("row").filter({ hasText: "compliance@northwind.example" });
  await row.getByText("All projects", { exact: true }).click();
  await row.getByRole("checkbox", { name: "Access to all projects" }).uncheck();
  await row.getByRole("checkbox", { name: "Gulf Distribution" }).check();
  await row.getByRole("button", { name: "Save access" }).click();
  await expect(row.getByText("1 project", { exact: true })).toBeVisible();
});
