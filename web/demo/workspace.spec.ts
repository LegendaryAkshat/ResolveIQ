import { expect, test } from "@playwright/test";

const workspace = "https://resolveiq-cuqw.onrender.com/";
const health = workspace + "api/health";

test("sign-in waits through a gateway error and a loading page", async ({
  page,
}) => {
  let checks = 0;
  await page.route(health, async (route) => {
    expect(route.request().method()).toBe("GET");
    expect(await route.request().headerValue("cookie")).toBeNull();
    expect(await route.request().headerValue("referer")).toBeNull();
    checks++;
    if (checks === 1) return route.fulfill({ status: 502 });
    if (checks === 2)
      return route.fulfill({ contentType: "text/html", body: "Starting" });
    return route.fulfill({ json: { status: "ok" } });
  });
  await page.route(workspace, (route) =>
    route.fulfill({ contentType: "text/html", body: "Ready to sign in" }),
  );
  await page.goto("./workspace.html");
  await expect(page.getByRole("progressbar")).toBeVisible();
  await expect(page).toHaveURL(workspace, { timeout: 23000 });
  expect(checks).toBe(3);
});

test("an unavailable workspace leaves a retry and a working public demo", async ({
  page,
}) => {
  await page.setViewportSize({ width: 360, height: 780 });
  await page.clock.install();
  let checks = 0;
  await page.route(health, (route) => {
    checks++;
    return route.abort();
  });
  await page.goto("./workspace.html");
  await expect.poll(() => checks, { timeout: 15000 }).toBe(1);
  await page.clock.fastForward(241000);
  await expect(
    page.getByRole("heading", { name: "Workspace unavailable" }),
  ).toBeVisible();
  const stopped = checks;
  await page.clock.fastForward(60000);
  expect(checks).toBe(stopped);
  await page.getByRole("button", { name: "Try again" }).click();
  await expect.poll(() => checks).toBe(stopped + 1);
  await page.getByRole("link", { name: "Open the public demo" }).click();
  await expect(page.getByRole("button", { name: "Run sample" })).toBeVisible();
  await expect(
    page.getByRole("link", { name: "Workspace sign-in" }),
  ).toHaveAttribute("href", "./workspace.html");
});
