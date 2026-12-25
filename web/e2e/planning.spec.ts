import { expect, test, type Page } from "@playwright/test";

async function openShortage(page: Page) {
  await page.goto("/");
  const dialog = page.getByRole("dialog");
  await page.getByRole("button", { name: "New case" }).click();
  await dialog.getByRole("button", { name: "Out of stock" }).click();
  await dialog.getByRole("button", { name: "Investigate case" }).click();
  const main = page.getByRole("main");
  await expect(
    main.getByRole("heading", { name: "Compare replacements" }),
  ).toBeVisible();
  await expect(
    main.getByRole("radio", { name: /Compatible part/ }),
  ).toBeChecked();
  await expect(main.getByText("₹26,340")).toBeVisible();
  return main;
}

async function requestApproval(page: Page) {
  const main = await openShortage(page);
  const dialog = page.getByRole("dialog");
  await main.getByRole("button", { name: "Request manager approval" }).click();
  await dialog
    .getByLabel("Reason for request")
    .fill("Customer accepts the revised cushion.");
  await dialog
    .getByRole("button", { name: "Request manager approval" })
    .click();
  await expect(main.getByText("Review proposed replacement")).toBeVisible();
  return main;
}

test("manager approval uses the proposed SKU and updates savings exactly once", async ({
  page,
}) => {
  const workspace = async () =>
    (await page.request.get("/api/workspace")).json();
  const before = await workspace();
  const main = await requestApproval(page);
  const dialog = page.getByRole("dialog");
  await expect(
    page.getByRole("button", { name: "1 awaiting manager review" }),
  ).toBeVisible();
  expect((await workspace()).inventory).toEqual(before.inventory);
  await page.reload();
  await page.getByRole("button", { name: "1 awaiting manager review" }).click();
  await main.getByRole("button", { name: "Approve and reserve" }).click();
  const confirm = dialog.getByRole("button", { name: "Approve and reserve" });
  await expect(confirm).toBeDisabled();
  await dialog
    .getByLabel("Manager decision note")
    .fill("Verified the fit against the service catalog.");
  const code = dialog.getByLabel("Manager code");
  await code.fill("wrong");
  await confirm.click();
  await expect(dialog.getByRole("alert")).toHaveText(/valid manager code/);
  await expect(code).toHaveValue("");
  await code.fill("playwright-only");
  await confirm.click();
  await expect(main.getByText("Reserved 1 × NOL-SC-02")).toBeVisible();
  await expect(
    main.getByRole("button", { name: "Approve and reserve" }),
  ).toHaveCount(0);
  const current = await workspace();
  expect(current.inventory).toEqual({
    ...before.inventory,
    "NOL-SC-02": before.inventory["NOL-SC-02"] - 1,
  });
  await main.getByRole("button", { name: "History" }).click();
  await expect(dialog.getByText(/Verified the fit/)).toBeVisible();
  await page.keyboard.press("Escape");
  await page.getByRole("button", { name: "Inventory" }).click();
  await page.getByLabel("Search Inventory").fill("NOL-SC-02");
  await expect(
    page.getByText("Revised seat cushion · fits NOL-SC-01"),
  ).toBeVisible();
  await page.getByRole("button", { name: "Insights" }).click();
  const previousSavings = before.cases
    .filter((c: { status: string }) => c.status === "Approved")
    .reduce(
      (sum: number, c: { product: string; finding: { part: string } }) => {
        const product = before.products.find(
          (p: { sku: string }) => p.sku === c.product,
        );
        return (
          sum +
          product.replacement_cost -
          product.parts.find((p: { sku: string }) => p.sku === c.finding.part)
            .cost
        );
      },
      0,
    );
  await expect(
    main.getByText("₹" + (previousSavings + 26340).toLocaleString("en-IN")),
  ).toBeVisible();
});

test("mobile users can revise a declined proposal and request sourcing", async ({
  page,
}) => {
  await page.setViewportSize({ width: 390, height: 844 });
  const main = await requestApproval(page);
  const dialog = page.getByRole("dialog");
  await main.getByRole("button", { name: "Return for revision" }).click();
  await dialog
    .getByLabel("Manager decision note")
    .fill("Confirm the shade with the supplier first.");
  await dialog.getByLabel("Manager code").fill("playwright-only");
  await dialog.getByRole("button", { name: "Return for revision" }).click();
  await expect(main.getByText(/Confirm the shade/)).toBeVisible();
  await main.getByRole("radio", { name: /Source original/ }).check();
  await expect(main.getByText("₹26,590")).toBeVisible();
  await main.getByRole("button", { name: "Start sourcing" }).click();
  await dialog
    .getByLabel("Reason for request")
    .fill("Waiting for the original shade.");
  await dialog.getByRole("button", { name: "Start sourcing" }).click();
  await expect(main.getByText("Sourcing the original part")).toBeVisible();
  await main.getByRole("button", { name: "Recheck stock" }).click();
  await expect(main.getByText("Compare replacements")).toBeVisible();
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(390);
});

test("the lab compares options without actions or reservations", async ({
  page,
}) => {
  await page.goto("/#test-lab");
  await page.getByRole("button", { name: /Out of stock/ }).click();
  await page.getByRole("button", { name: "Run test" }).click();
  await expect(page.getByText("Compare replacements")).toBeVisible();
  await expect(
    page.getByText("Compatible part", { exact: true }),
  ).toBeVisible();
  await expect(
    page.getByText("Source original", { exact: true }),
  ).toBeVisible();
  await expect(
    page.getByRole("button", { name: "Request manager approval" }),
  ).toHaveCount(0);
  const stock = page.getByLabel("Simulated stock");
  const run = page.getByRole("button", { name: "Run test" });
  await stock.selectOption("unit");
  await run.click();
  await expect(page.getByText("Whole product", { exact: true })).toBeVisible();
  await stock.selectOption("empty");
  await run.click();
  await expect(
    page.getByText("Source original", { exact: true }),
  ).toBeVisible();
  await expect(page.getByText("Whole product", { exact: true })).toHaveCount(0);
  await stock.selectOption("restocked");
  await run.click();
  await expect(
    page.getByRole("heading", { name: "Recommend replacement" }),
  ).toBeVisible();
});
