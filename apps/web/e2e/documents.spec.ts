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
