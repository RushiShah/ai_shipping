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

/** Uploads samples as one set and lands on its page. */
async function uploadSet(page: Page, ...names: string[]) {
  await page.goto("/documents");
  await page.getByLabel("Files").setInputFiles(names.map(sample));
  await page.getByRole("button", { name: "Upload" }).click();
  await expect(page.getByRole("heading", { name: "Document set" })).toBeVisible();
}

test("upload the matching pair and watch them get read", async ({ page }) => {
  await signIn(page, "operator@northwind.example");
  await page.getByRole("link", { name: "Documents", exact: true }).click();
  await uploadSet(page, "matching-invoice.pdf", "matching-packing-list.pdf");
  await expect(page.getByRole("cell", { name: "Needs review" })).toHaveCount(2);
  await expect(page.getByRole("link", { name: "matching-invoice.pdf" })).toBeVisible();
});

test("a pair that disagrees lists the differences", async ({ page }) => {
  await signIn(page, "operator@northwind.example");
  await uploadSet(page, "differences-invoice.pdf", "differences-packing-list.pdf");
  await expect(page.getByRole("heading", { name: "Differences" })).toBeVisible();
  await expect(page.getByText("The gross weights differ by more than 1%")).toBeVisible();
});

test("a large file goes through the proxy whole, and one over 10 MB is refused", async ({
  page,
}) => {
  await signIn(page, "operator@northwind.example");
  const me = await (await page.request.get("/api/v1/auth/me")).json();
  const projects = await (await page.request.get("/api/v1/projects")).json();
  const post = (name: string, size: number) => {
    const buffer = Buffer.alloc(size, "0");
    buffer.write("%PDF-1.7\n");
    return page.request.post("/api/v1/documents", {
      headers: { "X-CSRF-Token": me.csrf_token },
      multipart: {
        project_id: projects.items[0].id,
        file: { name, mimeType: "application/pdf", buffer },
      },
    });
  };
  const limit = 10 * 1024 * 1024;

  const whole = await post("exactly.pdf", limit);
  expect(whole.status()).toBe(201);
  expect((await whole.json()).document.size_bytes).toBe(limit);

  const over = await post("over.pdf", limit + 200_000);
  expect(over.status()).toBe(413);
  const listed = await (await page.request.get("/api/v1/documents?q=over.pdf")).json();
  expect(listed.total).toBe(0);
});

test("a viewer sees documents but no upload button", async ({ page }) => {
  await signIn(page, "viewer@northwind.example");
  await page.getByRole("link", { name: "Documents", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Documents" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Upload" })).toHaveCount(0);
});

async function open(page: Page, filename: string) {
  await page.getByRole("link", { name: filename }).first().click();
  await expect(page.getByRole("heading", { name: filename })).toBeVisible();
}

test("correct a low-confidence field, confirm, and see the change history", async ({ page }) => {
  await signIn(page, "operator@northwind.example");
  await uploadSet(page, "low-confidence-invoice.pdf");
  await open(page, "low-confidence-invoice.pdf");
  await expect(page.getByText("Simulated reading")).toBeVisible();
  const confirmButton = page.getByRole("button", { name: "Confirm" });
  await expect(confirmButton).toBeDisabled();

  await page.getByRole("textbox", { name: "Buyer name" }).fill("Gulf Supplies");
  await page.getByRole("checkbox", { name: "Checked: Total value" }).check();
  await page.getByRole("button", { name: "Save", exact: true }).click();
  await expect(confirmButton).toBeEnabled();
  await confirmButton.click();
  await expect(page.getByText("Confirmed", { exact: true })).toBeVisible();
  await expect(page.getByRole("cell", { name: "Gulf Industrial Supplies LLC" })).toBeVisible();
});

test("an unreadable file can be entered by hand", async ({ page }) => {
  const name = `scan-${Date.now()}.pdf`;
  await signIn(page, "operator@northwind.example");
  await page.goto("/documents");
  await page
    .getByLabel("Files")
    .setInputFiles({ name, mimeType: "application/pdf", buffer: Buffer.from("%PDF-1.7\n") });
  await page.getByRole("button", { name: "Upload" }).click();
  await expect(page.getByRole("heading", { name: "Document set" })).toBeVisible();
  await expect(page.getByRole("table").getByText("Failed", { exact: true })).toBeVisible();
  await open(page, name);
  await expect(page.getByText("only understands the sample files")).toBeVisible();

  await page.getByRole("combobox", { name: "Document type" }).selectOption("packing_list");
  await page.getByRole("button", { name: "Enter by hand" }).click();
  await page.getByRole("textbox", { name: "Consignee name" }).fill("Typed By Hand");
  await page.getByRole("button", { name: "Add package" }).click();
  await page.getByRole("spinbutton", { name: "Package 1 count" }).fill("2");
  await page.getByRole("spinbutton", { name: "Package 1 weight" }).fill("10");
  await page.getByRole("combobox", { name: "Package 1 weight unit" }).selectOption("kg");
  await page.getByRole("button", { name: "Save", exact: true }).click();
  await page.getByRole("button", { name: "Confirm" }).click();
  await expect(page.getByText("Confirmed", { exact: true })).toBeVisible();
});

test("a failed reading can be retried", async ({ page }) => {
  await signIn(page, "operator@northwind.example");
  await uploadSet(page, "always-fails.pdf");
  await expect(page.getByText("Failed", { exact: true })).toBeVisible({ timeout: 20_000 });
  await open(page, "always-fails.pdf");
  await page.getByRole("button", { name: "Retry" }).click();
  await expect(page.getByText(/^(Queued|Processing)$/)).toBeVisible();
  await expect(page.getByText("Failed", { exact: true })).toBeVisible({ timeout: 20_000 });
});

/** Opens each file of the set on screen, confirms it, and comes back. */
async function confirmAll(page: Page, ...names: string[]) {
  for (const name of names) {
    await open(page, name);
    await page.getByRole("button", { name: "Confirm" }).click();
    await expect(page.getByText("Confirmed", { exact: true })).toBeVisible();
    await page.getByRole("link", { name: "Open set" }).click();
    await expect(page.getByRole("heading", { name: "Document set" })).toBeVisible();
  }
}

test("matching pair: confirm both, create the shipment, see its documents", async ({ page }) => {
  const reference = `DOC-${Date.now()}`;
  const names = ["matching-invoice.pdf", "matching-packing-list.pdf"];
  await signIn(page, "operator@northwind.example");
  await uploadSet(page, ...names);
  await confirmAll(page, ...names);
  await page.getByRole("link", { name: "Create shipment" }).click();
  await expect(page.getByRole("textbox", { name: "Origin city" })).toHaveValue("Pune");
  await expect(page.getByRole("textbox", { name: "Consignee name" })).toHaveValue(
    "Gulf Industrial Supplies LLC",
  );
  await expect(page.getByRole("spinbutton", { name: "Package 1 count" })).toHaveValue("4");
  await page.getByRole("textbox", { name: "Reference", exact: true }).fill(reference);
  await page.getByRole("button", { name: "Create shipment" }).click();

  await expect(page.getByRole("heading", { name: "Timeline" })).toBeVisible();
  await expect(page.getByText(reference)).toBeVisible();
  await expect(page.getByRole("link", { name: "matching-invoice.pdf" })).toBeVisible();
});

test("differences must be acknowledged before creating", async ({ page }) => {
  const names = ["differences-invoice.pdf", "differences-packing-list.pdf"];
  await signIn(page, "operator@northwind.example");
  await uploadSet(page, ...names);
  await confirmAll(page, ...names);
  await page.getByRole("link", { name: "Create shipment" }).click();
  await page.getByRole("textbox", { name: "Reference", exact: true }).fill(`DIF-${Date.now()}`);
  const create = page.getByRole("button", { name: "Create shipment" });
  await expect(create).toBeDisabled();
  await page.getByRole("checkbox", { name: "I have seen these differences" }).check();
  await create.click();
  await expect(page.getByRole("heading", { name: "Timeline" })).toBeVisible();
});

test("attach a set to an existing shipment and remove the link", async ({ page }) => {
  await signIn(page, "operator@northwind.example");
  await uploadSet(page, "matching-invoice.pdf");
  const picker = page.getByRole("combobox", { name: "Shipment to attach" });
  await expect(picker.getByRole("option")).not.toHaveCount(1);
  await picker.selectOption({ index: 1 });
  await page.getByRole("button", { name: "Attach" }).click();
  await page.getByRole("button", { name: "Remove link" }).click();
  await expect(picker).toBeVisible();
});

test("a refused file is named, the others still upload, and none twice", async ({ page }) => {
  const stamp = Date.now();
  const pdf = (name: string, body = "%PDF-1.7\n") => ({
    name: `${name}-${stamp}.pdf`,
    mimeType: "application/pdf",
    buffer: Buffer.from(body),
  });
  await signIn(page, "operator@northwind.example");
  await page.goto("/documents");
  await page.getByLabel("Files").setInputFiles([pdf("one"), pdf("bad", "not a pdf"), pdf("three")]);
  await page.getByRole("button", { name: "Upload" }).click();
  await expect(page.getByRole("main").getByRole("alert")).toContainText(`bad-${stamp}.pdf`);
  await page.getByRole("button", { name: "Upload" }).click();
  await expect(page.getByRole("main").getByRole("alert")).toContainText("Choose at least one file");
  await page.getByRole("link", { name: "Open the set" }).click();
  await expect(page.getByRole("link", { name: `one-${stamp}.pdf` })).toHaveCount(1);
  await expect(page.getByRole("link", { name: `three-${stamp}.pdf` })).toHaveCount(1);
});

test("changing the type warns first, and changing back restores the values", async ({ page }) => {
  await signIn(page, "operator@northwind.example");
  await uploadSet(page, "matching-invoice.pdf");
  await open(page, "matching-invoice.pdf");
  const type = page.getByRole("combobox", { name: "Document type" });
  const asked: string[] = [];
  page.on("dialog", (dialog) => {
    asked.push(dialog.message());
    void dialog.accept();
  });
  await type.selectOption("packing_list");
  await page.getByRole("button", { name: "Change type" }).click();
  await expect(page.getByRole("textbox", { name: "Consignee name" })).toBeVisible();
  await type.selectOption("commercial_invoice");
  await page.getByRole("button", { name: "Change type" }).click();
  await expect(page.getByRole("textbox", { name: "Invoice number" })).toHaveValue("INV-2026-001");
  expect(asked[0]).toContain("set aside");
});
