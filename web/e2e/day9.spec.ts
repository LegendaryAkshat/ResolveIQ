import { test, expect } from "./session";
import path from "node:path";
import { readFile } from "node:fs/promises";

test("multiple views, timing detail and private report", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: "New case" }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByRole("button", { name: "Load example" }).click();
  const upload = dialog.getByLabel("Product photo", { exact: true });
  const files = ["chair", "split"].map((name) =>
    path.resolve("public/products/" + name + ".webp"),
  );
  await upload.setInputFiles([...files, ...files]);
  await dialog.getByRole("button", { name: "Investigate case" }).click();
  await expect(dialog).toContainText("Choose up to three");
  await upload.setInputFiles(files);
  await dialog.getByRole("button", { name: "Investigate case" }).click();
  await expect(page.getByText("2 views compared")).toBeVisible();
  await page.locator(".claim-angles button").nth(1).click();
  await expect(dialog).toContainText("Customer view 2");
  await page.keyboard.press("Escape");
  await page.locator(".stage-times summary").click();
  await expect(page.locator(".stage-times")).toContainText(
    "Evidence reconciliation",
  );
  const download = page.waitForEvent("download");
  await page.getByRole("link", { name: "Download PDF" }).click();
  const pdf = await download;
  expect(pdf.suggestedFilename()).toMatch(/^ResolveIQ-\d+-v1.pdf$/);
  expect((await readFile(await pdf.path())).subarray(0, 5).toString()).toBe(
    "%PDF-",
  );
});
test("mobile service trends respect the sample filter", async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 810 });
  await page.goto("/");
  await page.getByRole("button", { name: "Insights" }).click();
  await page.locator(".service-trends summary").click();
  await expect(page.locator(".trend-grid")).toContainText("Prior 7 days");
  await page.getByLabel("Activity period").selectOption("30");
  await expect(page.locator(".trend-grid")).toContainText("Prior 30 days");
  await page.getByLabel("Include sample cases").uncheck();
  await expect(page.locator(".trend-grid")).toContainText("No matching cases");
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(360);
});
