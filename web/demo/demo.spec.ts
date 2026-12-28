import { expect, test } from "@playwright/test";

test("all four investigations and reports work without a backend", async ({
  page,
  baseURL,
}) => {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  page.on("response", (r) => {
    if (r.status() >= 400) errors.push(r.url());
  });
  await page.route("**/*", (route) => {
    const url = route.request().url();
    if (url.startsWith(baseURL!) && !url.includes("/api/"))
      return route.continue();
    errors.push(url);
    return route.abort();
  });
  await page.goto("./");
  await page.getByRole("button", { name: "Guided examples" }).click();
  await expect(page.getByText(/Recorded results/)).toBeVisible();
  await expect(page.getByRole("img")).toHaveCount(2);
  for (const image of await page.getByRole("img").all()) {
    await expect
      .poll(() => image.evaluate((i: HTMLImageElement) => i.naturalWidth))
      .toBeGreaterThan(0);
  }
  const button = (name: string) => page.getByRole("button", { name });
  for (const [scenario, title, decision] of [
    ["repair", "Original claim", "Replace one part"],
    ["conflict", "Different invoice", "Escalate the claim"],
    ["shortage", "No stock", "Request a substitute"],
    ["no-photo", "Missing photo", "Ask for evidence"],
  ]) {
    await button(title).click();
    await button("Show investigation").click();
    await expect(page.getByRole("heading", { name: decision })).toBeVisible();
    const report = page.getByRole("link", { name: "Download PDF" });
    await expect(report).toHaveAttribute("href", "./" + scenario + ".pdf");
    const download = page.waitForEvent("download");
    await report.click();
    const file = await download;
    expect(file.suggestedFilename()).toBe(scenario + ".pdf");
    const stream = await file.createReadStream();
    const bytes = [];
    for await (const chunk of stream) bytes.push(chunk);
    expect(Buffer.concat(bytes).subarray(0, 5).toString()).toBe("%PDF-");
    if (scenario === "shortage") {
      await button("Send to demo manager").click();
      await button("Simulate manager approval").click();
      await expect(page.locator(".tour-draft p")).toContainText(
        "Service front leg",
      );
    }
  }
  expect(errors).toEqual([]);
});

test("mobile review and evidence still work after disconnecting", async ({
  page,
  context,
}) => {
  await page.setViewportSize({ width: 360, height: 780 });
  await page.goto("./");
  await page.getByRole("button", { name: "Guided examples" }).click();
  await page.getByRole("button", { name: "Start timed review" }).click();
  await context.setOffline(true);
  await page.getByRole("button", { name: "Replace one part" }).click();
  await expect(page.locator(".trial-stats")).toContainText("1/1 matched");
  await expect(page.locator(".tour-cost")).toContainText("₹5,840");
  await page.locator(".tour-proof summary").first().click();
  await page.locator(".tour-proof .citations button").first().click();
  await expect(page.getByRole("dialog")).toBeVisible();
  await page.keyboard.press("Escape");
  await page.getByRole("button", { name: /Different invoice/ }).click();
  await page.getByRole("button", { name: "Show investigation" }).click();
  await expect(
    page.getByRole("heading", { name: "Escalate the claim" }),
  ).toBeVisible();
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(360);
});
