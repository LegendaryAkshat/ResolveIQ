import { expect, test, type Page } from "@playwright/test";

const button = (page: Page, name: string) =>
  page.getByRole("button", { name, exact: true });

test("guest walkthrough separates the four routes without workspace access", async ({
  page,
}) => {
  const calls: string[] = [];
  page.on("request", (request) => {
    const path = new URL(request.url()).pathname;
    if (path.startsWith("/api/")) calls.push(request.method() + " " + path);
  });
  await page.goto("/");
  await page.getByRole("link", { name: /Try the interactive demo/ }).click();
  await button(page, "Show investigation").click();
  await expect(page.getByText("₹5,840", { exact: true })).toBeVisible();
  await page.locator(".tour-proof summary").first().click();
  await page
    .locator(".tour-proof")
    .getByRole("button", { name: /§1.1/ })
    .first()
    .click();
  await expect(page.getByRole("dialog")).toContainText("Proof of purchase");
  await page.keyboard.press("Escape");
  await button(page, "Simulate approval").click();
  await expect(
    page.getByText(/Real stock and claims are unchanged/),
  ).toBeVisible();
  await page.getByRole("button", { name: /Different invoice/ }).click();
  await button(page, "Show investigation").click();
  await expect(
    page.getByRole("heading", { name: "Escalate the claim" }),
  ).toBeVisible();
  await expect(button(page, "Simulate approval")).toHaveCount(0);
  await page.getByRole("button", { name: /No stock/ }).click();
  await button(page, "Show investigation").click();
  await button(page, "Send to demo manager").click();
  await expect(page.locator(".tour-draft p")).toContainText(
    "reviewing a replacement",
  );
  await button(page, "Simulate manager approval").click();
  await expect(page.locator(".tour-draft p")).toContainText(
    "Service front leg",
  );
  await page.getByRole("button", { name: /Missing photo/ }).click();
  await button(page, "Show investigation").click();
  await expect(
    page.getByRole("heading", { name: "Ask for evidence" }),
  ).toBeVisible();
  await expect(page.locator(".tour-draft p")).toContainText("clear photo");
  await button(page, "Reset").click();
  await expect(button(page, "Show investigation")).toBeVisible();
  await page.getByRole("link", { name: "Sign in" }).click();
  await expect(page.getByLabel("Username")).toBeVisible();
  expect(
    calls.every(
      (p) => p === "GET /api/auth/session" || p.startsWith("GET /api/demo/"),
    ),
  ).toBeTruthy();
  expect((await page.request.get("/api/workspace")).status()).toBe(401);
});

test("mobile timed choice carries over to Insights and can be cleared", async ({
  page,
}) => {
  await page.setViewportSize({ width: 360, height: 780 });
  await page.goto("/#demo");
  const scenarios = page.getByRole("navigation", { name: "Demo scenarios" });
  await expect(scenarios.getByRole("button")).toHaveCount(4);
  for (const option of await scenarios.getByRole("button").all()) {
    await expect(option).toBeInViewport({ ratio: 1 });
  }
  await button(page, "Start timed review").click();
  await button(page, "Escalate the claim").click();
  await expect(page.getByRole("status")).toContainText("routes differ");
  await expect(page.locator(".trial-stats")).toContainText("0/1 matched");
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(360);
  await page.getByRole("link", { name: "Sign in" }).click();
  await page.getByLabel("Username").fill("viewer");
  await page.getByLabel("Password").fill("playwright-viewer");
  await button(page, "Sign in").click();
  await button(page, "Insights").click();
  await expect(page.locator(".impact")).toContainText("1 timed review");
  await page.getByLabel("Include sample cases").uncheck();
  await expect(page.locator(".impact")).toContainText(
    "No priced approvals yet",
  );
  await button(page, "Clear timings").click();
  await expect(page.locator(".trial-stats")).toHaveCount(0);
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(360);
});

test("demo retries a failed read and does not reuse a stale result", async ({
  page,
}) => {
  await page.route("**/api/demo/repair", (r) => r.fulfill({ status: 503 }), {
    times: 1,
  });
  await page.goto("/#demo");
  await button(page, "Try again").click();
  await button(page, "Start timed review").click();
  await page.getByRole("button", { name: /Different invoice/ }).click();
  await expect(button(page, "Show investigation")).toBeVisible();
  await expect(page.locator(".trial-stats")).toHaveCount(0);
});
