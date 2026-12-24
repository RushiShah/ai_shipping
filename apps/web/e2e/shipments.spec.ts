import { expect, test, type Page } from "@playwright/test";

const PASSWORD = process.env.DEMO_PASSWORD ?? "DemoPass!2026";

async function signIn(page: Page, email: string) {
  await page.goto("/login");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill(PASSWORD);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("heading", { name: "Control Tower" })).toBeVisible();
}

const combo = (page: Page, name: string) => page.getByRole("combobox", { name, exact: true });

test("create a draft in the wizard and move it along the lifecycle", async ({ page }) => {
  const reference = `E2E-${Date.now()}`;
  await signIn(page, "operator@northwind.example");
  await page.getByRole("link", { name: "Shipments", exact: true }).click();
  await page.getByRole("link", { name: "New shipment" }).click();

  await page.getByRole("textbox", { name: "Reference", exact: true }).fill(reference);
  await page.getByRole("button", { name: "Next" }).click();
  await page.getByRole("textbox", { name: "Origin city" }).fill("Pune");
  await page.getByRole("textbox", { name: "Origin country (2 letters)" }).fill("IN");
  await page.getByRole("textbox", { name: "Destination city" }).fill("Dubai");
  await page.getByRole("textbox", { name: "Destination country (2 letters)" }).fill("AE");
  await page.getByRole("textbox", { name: "Shipper" }).fill("Aster Components");
  await page.getByRole("button", { name: "Next" }).click();
  await page.getByRole("button", { name: "Create draft" }).click();

  await expect(page.getByText(reference)).toBeVisible();
  const moves = page.getByRole("group", { name: "Change status" });
  await moves.getByRole("button", { name: "Ready for dispatch" }).click();
  await moves.getByRole("button", { name: "Booked" }).click();
  await expect(moves.getByRole("button", { name: "Pickup scheduled" })).toBeVisible();
  const timeline = page.getByRole("list", { name: "Timeline" }).getByRole("listitem");
  await expect(timeline).toHaveCount(2);
  await expect(timeline.first()).toContainText("Booked");

  await page.getByRole("link", { name: "Back to shipments" }).click();
  await page.getByRole("textbox", { name: "Reference or tracking" }).fill(reference);
  await page.getByRole("button", { name: "Apply filters" }).click();
  await expect(page).toHaveURL(new RegExp(`q=${reference}`));
  await expect(page.getByRole("row")).toHaveCount(2);
});

test("a viewer can read shipments but not change them", async ({ page }) => {
  await signIn(page, "viewer@northwind.example");
  await page.goto("/shipments");
  await expect(page.getByRole("link", { name: "New shipment" })).toHaveCount(0);
  await expect(page.getByRole("link", { name: "Export CSV" })).toHaveCount(0);
  await page.getByRole("table").getByRole("link").first().click();
  await expect(page.getByRole("heading", { name: "Timeline" })).toBeVisible();
  await expect(page.getByRole("group", { name: "Change status" })).toHaveCount(0);
  await expect(page.getByText("Edit details")).toHaveCount(0);
});

test("import shows the bad row and creates the good one", async ({ page }) => {
  const reference = `CSV-${Date.now()}`;
  const header =
    "reference,project,mode,origin_city,origin_country,destination_city,destination_country";
  const csv = [
    header,
    `${reference},India Exports,road,Pune,IN,Dubai,AE`,
    `${reference}-BAD,India Exports,rocket,Pune,IN,Dubai,AE`,
  ].join("\n");
  await signIn(page, "operator@northwind.example");
  await page.goto("/shipments/import");
  await page
    .getByLabel("CSV file")
    .setInputFiles({ name: "s.csv", mimeType: "text/csv", buffer: Buffer.from(csv) });
  await page.getByRole("button", { name: "Check file" }).click();
  await expect(page.getByText("2 rows: 1 valid, 1 problem(s), 0 created.")).toBeVisible();
  await expect(page.getByRole("cell", { name: "mode" })).toBeVisible();
  await page.getByRole("button", { name: "Import valid rows" }).click();
  await expect(page.getByText("1 created.")).toBeVisible();
});

test("an administrator sees the carriers and their services", async ({ page }) => {
  await signIn(page, "org_admin@northwind.example");
  await page.getByRole("link", { name: "Carriers" }).click();
  await page.getByRole("link", { name: "Meridian Express" }).click();
  await expect(page.getByText("Priority Parcel")).toBeVisible();
  await expect(combo(page, "Mode")).toBeVisible();
});

test("typed filters survive the option lists arriving late", async ({ page }) => {
  await signIn(page, "operator@northwind.example");
  let release = () => {};
  const held = new Promise<void>((resolve) => (release = resolve));
  await page.route(/\/api\/v1\/carriers/, async (route) => {
    await held;
    await route.continue();
  });
  await page.goto("/shipments");
  const search = page.getByRole("textbox", { name: "Reference or tracking" });
  await search.fill("typed early");
  release();
  await expect(combo(page, "Carrier").getByRole("option")).not.toHaveCount(1);
  await expect(search).toHaveValue("typed early");
});
