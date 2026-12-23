import { expect, test } from "@playwright/test";
import { readFile } from "node:fs/promises";
import path from "node:path";

test("run the examples, inspect a PDF and export only example results", async ({
  page,
}) => {
  await page.goto("/");
  await page.getByRole("button", { name: "Test lab" }).click();
  await page.getByRole("button", { name: "Run all 8 examples" }).click();
  await expect(page.getByRole("status")).toContainText("8 of 8 passed");
  await page.getByRole("button", { name: /Two-item PDF/ }).click();
  await expect(
    page.getByRole("heading", { name: "Request evidence" }),
  ).toBeVisible();
  await expect(page.getByText("Model MX-202")).toBeVisible();
  await expect(page.getByText("Blue chair")).toBeVisible();
  await page.getByRole("button", { name: /Conflicting SKUs/ }).click();
  await expect(page.getByText("Conflicting values")).toBeVisible();
  await page.getByLabel("Order ID", { exact: true }).fill("MY-CUSTOM-ORDER");
  await page.getByRole("button", { name: "Run test" }).click();
  await expect(
    page.getByText(/Invoice order ORD-61234 differs/).first(),
  ).toBeVisible();
  const download = page.waitForEvent("download");
  await page.getByRole("button", { name: "Export results" }).click();
  const report = await readFile(await (await download).path(), "utf8");
  expect(report).not.toContain("MY-CUSTOM-ORDER");
  const rows = JSON.parse(report);
  expect(rows).toHaveLength(8);
  expect(rows.every((row: { passed: boolean }) => row.passed)).toBe(true);
});

test("a custom report on day 15 changes the decision without changing the example", async ({
  page,
}) => {
  await page.goto("/#test-lab");
  const run = page.getByRole("button", { name: "Run test" });
  await run.click();
  await expect(page.getByText("Matches expectation")).toBeVisible();
  await page.getByLabel("Report date").fill("2026-12-23");
  await expect(page.getByText("Matches expectation")).toHaveCount(0);
  await run.click();
  await expect(
    page.getByRole("heading", { name: "Specialist review" }),
  ).toBeVisible();
  await page.getByText("Coverage unconfirmed").click();
  await expect(page.getByText(/15 days since purchase/)).toBeVisible();
  await page.getByRole("button", { name: "Reset" }).click();
  await expect(page.getByText("Matches expectation")).toBeVisible();
  await expect(page.getByLabel("Report date")).toHaveValue("2026-12-22");
});

test("only a clear missing part with consistent dates qualifies", async ({
  page,
}) => {
  await page.goto("/#test-lab");
  const complaint = page.getByLabel("Customer complaint");
  const invoice = page.getByRole("textbox", { name: "Invoice text" });
  const run = page.getByRole("button", { name: "Run test" });
  const review = page.getByRole("heading", { name: "Specialist review" });
  for (const text of [
    "No bolts are missing.",
    "The bolts are here but the manual is missing.",
  ]) {
    await complaint.fill(text);
    await run.click();
    await expect(review).toBeVisible();
  }
  await complaint.fill("One bolt is missing.");
  const original = await invoice.inputValue();
  await invoice.fill(original + "\nInvoice Date: 01 Jan 2020");
  await run.click();
  await expect(review).toBeVisible();
  await expect(
    page
      .getByRole("paragraph")
      .filter({ hasText: "more than one purchase date" }),
  ).toBeVisible();
  await invoice.fill(original);
  await run.click();
  await expect(
    page.getByRole("heading", { name: "Recommend replacement" }),
  ).toBeVisible();
});

test("test an invoice upload, handle an invalid file and retry on mobile", async ({
  page,
}) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/#test-lab");
  const file = page.getByLabel("Upload invoice", { exact: true });
  const run = page.getByRole("button", { name: "Run test" });
  await file.setInputFiles({
    name: "bad.pdf",
    mimeType: "application/pdf",
    buffer: Buffer.from("%PDF-fake"),
  });
  await run.click();
  const warning = page.getByRole("main").getByRole("alert");
  await expect(warning).toContainText("unlocked PDF");
  await file.setInputFiles(path.resolve("public/samples/chairs.pdf"));
  await run.click();
  await expect(page.getByText("Green chair")).toBeVisible();
  await expect(page.getByText("Expected ORD-61234")).toBeVisible();
  await expect(warning).toHaveCount(0);
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(390);
  await page.getByRole("button", { name: "Remove upload invoice" }).click();
  await expect(page.getByLabel("Invoice text")).toHaveValue(/SKU: LYN-02/);
});

test("case preview compares text invoices as the order is edited", async ({
  page,
}) => {
  await page.goto("/");
  await page.getByRole("button", { name: "New case" }).click();
  const dialog = page.getByRole("dialog");
  const order = dialog.getByLabel("Order ID");
  await order.fill("TEST-002");
  await dialog.getByLabel("Invoice", { exact: true }).setInputFiles({
    name: "proof.txt",
    mimeType: "text/plain",
    buffer: Buffer.from("Order ID: TEST-001\nSKU: AAR-01\nDate: 2026-12-14"),
  });
  await expect(dialog.getByText("Expected TEST-002")).toBeVisible();
  await order.fill("TEST-001");
  await expect(dialog.getByText("Matches", { exact: true })).toHaveCount(2);
});

test("compare two sample photos and reset the damage claim", async ({
  page,
}) => {
  await page.goto("/#test-lab");
  await page.getByRole("button", { name: /No damage photo/ }).click();
  const run = page.getByRole("button", { name: "Run test" });
  await run.click();
  await expect(page.getByText("Matches expectation")).toBeVisible();
  const vision = await page.getByText(/Local photo analysis is on/).isVisible();
  await page.getByRole("button", { name: "Cracked leg" }).click();
  await run.click();
  await expect(
    page.getByRole("heading", {
      name: vision ? "Recommend replacement" : "Specialist review",
    }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Whole chair" }).click();
  await run.click();
  await expect(
    page.getByRole("heading", { name: "Specialist review" }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Reset" }).click();
  await expect(
    page.getByRole("heading", { name: "Request evidence" }),
  ).toBeVisible();
});

test("photo presets show the selected reference and escalate conflicting evidence", async ({
  page,
}) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/#test-lab");
  await expect(
    page.getByRole("button", { name: "Wrong product", exact: true }),
  ).toBeVisible();
  const online = await page.getByText(/Local photo analysis is on/).isVisible();
  for (const [label, expected] of [
    ["Wrong product", "Possible wrong product"],
    ["Missing bolt", "Possible empty packet"],
    ["Dented drawer", "Possible dent"],
  ]) {
    await page.getByRole("button", { name: label, exact: true }).click();
    await page.getByRole("button", { name: "Run test" }).click();
    await expect(
      page.getByRole("heading", { name: "Specialist review" }),
    ).toBeVisible();
    const panel = page.locator(".inspection");
    await expect(panel.getByRole("img")).toHaveCount(2);
    await expect(panel).toContainText(
      online ? expected : "Local model unavailable",
    );
    expect(await panel.evaluate((el) => el.scrollWidth <= el.clientWidth)).toBe(
      true,
    );
  }
});
