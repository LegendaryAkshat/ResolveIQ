import { test, expect, type Page } from "@playwright/test";

async function signIn(page: Page, role: string) {
  await page.goto("/#test-lab");
  await page.getByLabel("Username").fill(role);
  await page.getByLabel("Password").fill("playwright-" + role);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(
    page.getByRole("button", { name: "Account " + role }),
  ).toBeVisible();
}

test("viewer deep links stay read only and logout clears other tabs", async ({
  page,
  context,
}) => {
  await signIn(page, "viewer");
  await expect(page.getByRole("button", { name: "Test lab" })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "New case" })).toHaveCount(0);
  await expect(page.getByText("Case history", { exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: "Add evidence" })).toHaveCount(
    0,
  );
  const second = await context.newPage();
  await second.goto("/");
  await expect(second.getByText("Case history", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Account viewer" }).click();
  await page.getByRole("button", { name: "Sign out" }).click();
  for (const tab of [page, second]) {
    await expect(tab.getByLabel("Username")).toBeVisible();
    await expect(tab.getByText("Case history", { exact: true })).toHaveCount(0);
  }
  expect((await page.request.get("/api/workspace")).status()).toBe(401);
});

test("agent can retry a failed login, reload and open the inbox on mobile", async ({
  page,
}) => {
  await page.setViewportSize({ width: 360, height: 760 });
  await page.goto("/");
  await page.getByLabel("Username").fill("agent");
  await page.getByLabel("Password").fill("incorrect");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("main").getByRole("alert")).toContainText(
    "Incorrect",
  );
  await page.getByLabel("Password").fill("playwright-agent");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("button", { name: "New case" })).toBeVisible();
  await page.reload();
  await expect(
    page.getByRole("button", { name: "Account agent" }),
  ).toBeVisible();
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(360);
  await page.context().clearCookies();
  await page.getByRole("button", { name: "Refresh workspace" }).click();
  await expect(page.getByRole("main").getByRole("alert")).toContainText(
    "session ended",
  );
});
