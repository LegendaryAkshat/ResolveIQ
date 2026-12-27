import { expect, test as base } from "@playwright/test";
export { expect, type Page } from "@playwright/test";

export const test = base.extend({
  page: async ({ page }, runTest) => {
    const response = await page.request.post("/api/auth/login", {
      headers: { "X-ResolveIQ": "workspace" },
      data: { username: "manager", password: "playwright-manager" },
    });
    expect(response.ok()).toBeTruthy();
    await runTest(page);
  },
});
