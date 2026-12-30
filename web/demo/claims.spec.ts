import { expect, test, type Page } from "@playwright/test";
import claims from "./claims.json";

const load = (page: Page) =>
  page.getByRole("button", { name: "Load sample files" });

test("load cycles through every sample before repeating, without starting the model", async ({
  page,
}) => {
  await page.setViewportSize({ width: 360, height: 780 });
  const downloads: string[] = [];
  page.on("request", (request) => {
    if (request.url().endsWith(".bin")) downloads.push(request.url());
  });
  await page.goto("./");
  expect(claims.length).toBeGreaterThanOrEqual(20);
  for (const key of ["order", "source", "photo", "notes"] as const) {
    expect(new Set(claims.map((item) => item[key])).size).toBe(claims.length);
  }
  for (const item of [...claims, claims[0]]) {
    await load(page).click();
    await expect(page.getByLabel("Claim order ID")).toHaveValue(item.order);
    await expect(page.getByLabel("What happened?")).toHaveValue(item.notes);
    await expect(page.getByLabel("Simulated stock")).toHaveValue(
      item.stock ?? "catalog",
    );
    await expect(page.getByRole("combobox").first()).toHaveValue(item.sku);
    await expect(page.getByRole("heading", { name: item.title })).toBeVisible();
    await expect(
      page.getByText(item.photo + ".webp", { exact: true }),
    ).toBeVisible();
    await expect(page.locator(".live-intro img").last()).toHaveAttribute(
      "src",
      "/ResolveIQ/sample-photos/" + item.photo + ".webp",
    );
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth),
    ).toBeLessThanOrEqual(360);
  }
  expect(downloads).toEqual([]);
});

test("a failed load keeps the previous claim and retries the same sample after Clear", async ({
  page,
}) => {
  await page.goto("./");
  const order = page.getByLabel("Claim order ID");
  await load(page).click();
  await expect(order).toHaveValue(claims[0].order);
  await page.route(
    "**/sample-photos/" + claims[1].photo + ".webp",
    (route) => route.fulfill({ status: 503 }),
    { times: 1 },
  );
  await load(page).click();
  await expect(page.locator(".live-error")).toContainText("retry");
  await expect(order).toHaveValue(claims[0].order);
  await page.getByRole("button", { name: "Clear", exact: true }).click();
  await expect(order).toHaveValue("");
  await load(page).click();
  await expect(order).toHaveValue(claims[1].order);
  await expect(page.locator(".live-error")).toHaveCount(0);
});

test("all sample photos and invoices run through the live investigation", async ({
  page,
}) => {
  test.setTimeout(240000);
  await page.goto("./");
  for (const [index, item] of claims.entries()) {
    await load(page).click();
    await expect(page.getByLabel("Claim order ID")).toHaveValue(item.order);
    await expect(page.locator(".tour-verdict")).toHaveCount(0);
    const action = index === 1 ? "Run sample" : "Run investigation";
    await page.getByRole("button", { name: action, exact: true }).click();
    const verdict = page.locator(".tour-verdict");
    await expect(verdict).toBeVisible({ timeout: 135000 });
    await expect(page.getByAltText("Claim evidence")).toBeVisible();
    const invoice = page.locator(".live-evidence > dl dd");
    const reported = await page.getByLabel("Reported on").inputValue();
    const purchased = new Date(Date.parse(reported) - item.days * 86400000)
      .toISOString()
      .slice(0, 10);
    await expect(invoice).toHaveText([
      item.invoiceOrder ?? item.order,
      item.sku,
      item.invoiceMissing === "date" ? "Unverified" : purchased,
    ]);
    if (item.invoiceOrder)
      await expect(verdict).toContainText("Specialist review");
    if (item.invoiceMissing === "date")
      await expect(verdict).toContainText("Request evidence");
  }
});
