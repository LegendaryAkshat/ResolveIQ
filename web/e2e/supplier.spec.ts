import { expect, test } from "@playwright/test";

test("a supplier delay, a verified delivery and final approval keep the same order", async ({
  page,
}) => {
  await page.goto("/");
  const dialog = page.getByRole("dialog");
  const main = page.getByRole("main");
  const button = (name: string) =>
    main.getByRole("button", { name, exact: true });
  const confirm = (name: string) =>
    dialog.getByRole("button", { name, exact: true });
  await page.getByRole("button", { name: "New case" }).click();
  await confirm("Out of stock").click();
  const order = await dialog.getByLabel("Order ID").inputValue();
  await confirm("Investigate case").click();
  await main.getByRole("radio", { name: /Source original/ }).check();
  await button("Start sourcing").click();
  await dialog
    .getByLabel("Reason for request")
    .fill("Original upholstery requested.");
  await confirm("Start sourcing").click();
  await expect(
    main.getByText("Loom Upholstery", { exact: true }),
  ).toBeVisible();
  await button("Update supplier").click();
  await dialog
    .getByLabel("Expected delivery", { exact: false })
    .fill(new Date(Date.now() + 3 * 86400000).toISOString().slice(0, 10));
  await dialog.getByLabel("Case note").fill("Supplier confirmed a date.");
  await confirm("Save update").click();
  await expect(main.getByText("Confirmed", { exact: true })).toBeVisible();
  await button("Update supplier").click();
  await dialog.getByLabel("Supplier response").selectOption("delay");
  await dialog.getByLabel("Case note").fill("Supplier needs more fabric.");
  await confirm("Save update").click();
  await expect(main.getByText("Delayed", { exact: true })).toBeVisible();
  await expect(main.getByText(/High ·/)).toBeVisible();
  await page.reload();
  await expect(main.getByText(order, { exact: true }).first()).toBeVisible();
  await page.setViewportSize({ width: 390, height: 844 });
  await page.getByRole("textbox", { name: "Search cases" }).fill(order);
  await page.locator(".case").click();
  await button("Receive stock").click();
  await dialog.getByLabel("Delivery reference").fill("GRN-90");
  await dialog.getByLabel("Case note").fill("Warehouse counted one cushion.");
  await dialog.getByLabel("Manager code").fill("wrong");
  await confirm("Confirm receipt").click();
  await expect(dialog.getByRole("alert")).toHaveText(/manager code/);
  await dialog.getByLabel("Manager code").fill("playwright-only");
  await confirm("Confirm receipt").click();
  await expect(main.getByText("1 in stock")).toBeVisible();
  await button("Approve replacement").click();
  await confirm("Approve replacement").click();
  await expect(main.getByText("Stock reserved")).toBeVisible();
  await button("History").click();
  await expect(dialog.getByText("Stock received")).toBeVisible();
  await expect(dialog.getByText(/GRN-90/)).toBeVisible();
  await expect(dialog.getByText("Supplier delayed")).toBeVisible();
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(390);
});

test("an operator drills into a part, date and case from Insights on mobile", async ({
  page,
}) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/");
  await page.getByRole("button", { name: "Insights" }).click();
  await expect(
    page.getByRole("heading", { name: "Operations overview" }),
  ).toBeVisible();
  await page.getByLabel("Activity period").selectOption("14");
  await expect(page.locator(".activity-plot button")).toHaveCount(14);
  await page.locator(".activity-plot button").last().click();
  await expect(page.getByRole("button", { name: /Clear .*×/ })).toBeVisible();
  const topRow = page.locator(".frequent > button").first();
  await page.getByRole("button", { name: "By product" }).click();
  await topRow.click();
  await expect(page.locator(".queue-row")).toHaveCount(
    Number(await topRow.locator("strong").innerText()),
  );
  await page.getByRole("button", { name: "By part" }).click();
  await topRow.click();
  const first = page.locator(".queue-row").first();
  await expect(first).toBeVisible();
  const id = (await first.locator("small").innerText()).split(" · ")[0];
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(390);
  await first.click();
  await expect(
    page.getByRole("main").getByText(id, { exact: true }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Back to inbox" }).click();
  await page.getByRole("button", { name: "Priority first" }).click();
  await expect(
    page.getByRole("button", { name: "Priority first" }),
  ).toHaveAttribute("aria-pressed", "true");
});

test("exclude samples and handle an empty dashboard", async ({ page }) => {
  await page.route("**/api/workspace?*", async (route) => {
    const response = await route.fetch();
    const data = await response.json();
    await route.fulfill({
      response,
      json: {
        ...data,
        cases: data.cases.filter((item: { sample: boolean }) => item.sample),
      },
    });
  });
  await page.goto("/");
  await page.getByRole("button", { name: "Insights" }).click();
  await page.getByLabel("Include sample cases").uncheck();
  await expect(page.getByText("No matching cases.")).toBeVisible();
  await expect(page.getByText("No decisions yet")).toBeVisible();
  await expect(page.getByText("₹0", { exact: true })).toBeVisible();
  await expect(page.getByText("No damaged parts identified.")).toBeVisible();
});
