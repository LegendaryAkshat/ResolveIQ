import { test, expect, type Page } from "@playwright/test";
import { resolve } from "node:path";
import { decide, parseInvoice, type Catalog, type Claim } from "./app/decision";
import { readFileSync } from "node:fs";

const catalog: Catalog = JSON.parse(
  readFileSync(resolve(__dirname, "catalog.json"), "utf8"),
);
const product = catalog.products[0];
const chair: Claim = {
  product,
  part: product.parts[0],
  notes: "",
  order: "ORD-65664",
  reported: "2026-12-28",
  missing: true,
};
const bill = "Order ID: ORD-65664\nSKU: AAR-01\nOrder date: 2026-12-14";
const submit = (page: Page) =>
  page.getByRole("button", { name: "Run investigation" }).click();
const invoice = (page: Page) => page.getByLabel("Invoice", { exact: true });
const photo = (page: Page) => page.getByLabel("Product photo", { exact: true });
const sample = (page: Page) =>
  page.getByRole("button", { name: "Load sample files" }).click();
const receipt = (text: string) => ({
  name: "invoice.txt",
  mimeType: "text/plain",
  buffer: Buffer.from(text),
});

test("coverage, missing information, ambiguous and unsafe claims remain conservative", () => {
  const verdict = (text: string, claim = chair) =>
    decide(
      claim,
      { invoice: { ...parseInvoice(text), method: "Text" } },
      catalog,
    ).title;
  expect(verdict(bill)).toBe("Recommend a part replacement");
  expect(verdict(bill.replace("12-14", "12-13"))).toBe("Specialist review");
  expect(verdict(bill.replace("12-14", "12-29"))).toBe("Specialist review");
  expect(verdict(bill.replace("12-14", "02-30"))).toBe("Request evidence");
  expect(verdict(bill.replace("2026-12-14", "03/04/2026"))).toBe(
    "Request evidence",
  );
  expect(verdict(bill + "\nSKU: LYN-02")).toBe("Specialist review");
  expect(verdict(bill + "\nOrder ID: ORD-64260")).toBe("Specialist review");
  expect(verdict(bill, { ...chair, missing: false })).toBe("Request evidence");
  for (const notes of [
    "I got hurt",
    "The leg is cracked",
    "Missing bolts too",
  ]) {
    expect(verdict(bill, { ...chair, notes })).toBe("Specialist review");
  }
  const sofa = catalog.products.find((p) => p.sku === "NOL-03")!;
  expect(
    verdict(bill.replace("AAR-01", "NOL-03"), {
      ...chair,
      product: sofa,
      part: sofa.parts[0],
    }),
  ).toBe("Request manager approval");
});

test("live CLIP distinguishes files with identical names without transmitting claims", async ({
  page,
  baseURL,
  context,
}) => {
  test.setTimeout(240000);
  const unexpected: string[] = [];
  const urls: string[] = [];
  context.on("request", (request) => {
    const url = request.url();
    urls.push(url);
    // Photo previews use local object URLs. These never leave the browser.
    if (url.startsWith("blob:" + new URL(baseURL!).origin + "/")) return;
    if (
      request.method() !== "GET" ||
      !url.startsWith(baseURL!) ||
      url.includes("/api/") ||
      url.includes("ORD-84167")
    )
      unexpected.push(url);
  });
  await page.goto("./");
  await sample(page);
  await expect(page.getByText("chair-invoice.txt")).toBeVisible();
  expect(urls.some((url) => url.endsWith(".onnx"))).toBe(false);
  await submit(page);
  const result = page.locator(".tour-verdict");
  await expect(result).toContainText("Recommend a part replacement", {
    timeout: 180000,
  });
  await expect(result).toContainText("₹5,840");
  await expect(page.locator(".live-evidence")).toContainText(
    "Crack or broken component",
  );
  await expect(page.getByAltText("Claim evidence")).toBeVisible();
  expect(urls.some((url) => url.endsWith(".onnx"))).toBe(true);
  await photo(page).setInputFiles({
    name: "split-leg.webp",
    mimeType: "image/webp",
    buffer: readFileSync(resolve(__dirname, "../public/products/sofa.webp")),
  });
  await expect(result).toHaveCount(0);
  await submit(page);
  await expect(result).toContainText("Specialist review", { timeout: 60000 });
  await expect(page.locator(".live-evidence")).toContainText(
    "Possible product mismatch",
  );
  expect(unexpected).toEqual([]);
});

test("a new invoice image goes through OCR and a PDF with no SKU asks for evidence", async ({
  page,
  baseURL,
  context,
}) => {
  test.setTimeout(90000);
  const external: string[] = [];
  context.on("request", (r) => {
    if (
      r.method() !== "GET" ||
      !r.url().startsWith(baseURL!) ||
      r.url().includes("93754")
    )
      external.push(r.url());
  });
  await page.setViewportSize({ width: 360, height: 780 });
  await page.goto("./");
  const png = await page.evaluate(() => {
    const canvas = document.createElement("canvas");
    canvas.width = 1000;
    canvas.height = 400;
    const c = canvas.getContext("2d")!;
    c.fillStyle = "white";
    c.fillRect(0, 0, 1000, 400);
    c.font = "44px Arial";
    c.fillStyle = "black";
    ["Order ID: ORD-93754", "SKU: AAR-01", "Date: 2026-12-21"].forEach((s, i) =>
      c.fillText(s, 42, 80 + i * 100),
    );
    return canvas.toDataURL().split(",")[1];
  });
  await invoice(page).setInputFiles({
    name: "order.png",
    mimeType: "image/png",
    buffer: Buffer.from(png, "base64"),
  });
  await submit(page);
  const proof = page.locator(".live-evidence");
  await expect(proof).toContainText("English OCR", { timeout: 60000 });
  await expect(proof).toContainText("ORD-93754");
  await expect(proof).toContainText("2026-12-21");
  await invoice(page).setInputFiles(
    resolve(__dirname, "../public/samples/chairs.pdf"),
  );
  await submit(page);
  await expect(proof).toContainText("PDF text", { timeout: 15000 });
  await expect(proof).toContainText("ORD-48291");
  await expect(proof).toContainText("Unverified");
  await expect(page.locator(".tour-verdict")).toContainText("Request evidence");
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(360);
  expect(external).toEqual([]);
});

test("invalid files clear previous evidence and failed inference never replays the sample", async ({
  page,
  context,
}) => {
  await page.goto("./");
  await invoice(page).setInputFiles(receipt(bill));
  await submit(page);
  await expect(page.locator(".tour-verdict")).toContainText("Request evidence");
  await invoice(page).setInputFiles(receipt(""));
  await expect(page.locator(".live-error")).toContainText("nonempty");
  await expect(page.locator(".tour-verdict")).toHaveCount(0);
  await photo(page).setInputFiles({
    name: "too-large.jpg",
    mimeType: "image/jpeg",
    buffer: Buffer.alloc(4194305),
  });
  await expect(page.locator(".live-error")).toContainText("4 MB");
  await photo(page).setInputFiles({
    name: "corrupt.jpg",
    mimeType: "image/jpeg",
    buffer: Buffer.from("oops"),
  });
  await submit(page);
  await expect(page.locator(".live-error")).toContainText("readable");
  await context.route("**/*.onnx", (r) => r.fulfill({ status: 503 }));
  await sample(page);
  await submit(page);
  await expect(page.locator(".live-error")).toContainText("photo model", {
    timeout: 15000,
  });
  await expect(page.locator(".tour-verdict")).toHaveCount(0);
  await page.getByRole("button", { name: "Clear", exact: true }).click();
  await expect(
    page.getByRole("button", { name: "Run investigation" }),
  ).toBeDisabled();
});
