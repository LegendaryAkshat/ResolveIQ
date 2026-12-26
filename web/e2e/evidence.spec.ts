import { expect, test } from "@playwright/test";

test("trace a claim to the exact guide and coverage clause", async ({
  page,
}) => {
  await page.goto("/");
  await page
    .getByRole("button", { name: /Cracked front leg/ })
    .first()
    .click();
  const trace = page.getByRole("list", { name: "Investigation timeline" });
  await expect(trace.getByText("Invoice · High confidence")).toBeVisible();
  await trace.getByText("Component identified").click();
  await trace.getByRole("button", { name: /AAR-FL-01/ }).click();
  const modal = page.getByRole("dialog");
  await expect(modal.getByText(/threaded fitting/)).toBeVisible();
  await page.keyboard.press("Escape");
  await trace.getByText("Within warranty").click();
  await trace.getByRole("button", { name: /§2.1/ }).click();
  await expect(modal.getByText(/365 days/)).toBeVisible();
});

test("a conflicting product blocks approval even with a matching invoice", async ({
  page,
}) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/");
  await page.getByRole("button", { name: "New case" }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByRole("button", { name: "Load example" }).click();
  await dialog
    .getByLabel("Customer complaint")
    .fill("The hardware kit is missing from my sofa.");
  await dialog.getByRole("button", { name: "Investigate case" }).click();
  const main = page.getByRole("main");
  await expect(
    main.getByText("Conflicting evidence", { exact: true }),
  ).toBeVisible();
  await expect(main.getByText("Decision · Low confidence")).toBeVisible();
  await expect(
    main.getByRole("button", { name: "Approve replacement" }),
  ).toHaveCount(0);
  await main.getByRole("button", { name: /§3.1 · Specialist review/ }).click();
  await expect(dialog.getByText(/Never infer a rejection/)).toBeVisible();
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(390);
});

test("search within one manual, inspect the passage and clear unrelated results", async ({
  page,
}) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/");
  await page.getByRole("button", { name: "Knowledge base" }).click();
  await page.getByLabel("Limit guides to a product").selectOption("AAR-01");
  const question = page.getByLabel("Ask a policy or assembly question");
  const search = page.getByRole("button", { name: "Search", exact: true });
  await question.fill("Where are the M6 bolts?");
  await search.click();
  await expect(page.getByRole("heading", { name: /AAR-HW-02/ })).toBeVisible();
  await page.getByRole("button", { name: /AAR-HW-02/ }).click();
  await expect(
    page.getByRole("dialog").getByText(/four washers/),
  ).toBeVisible();
  await page.keyboard.press("Escape");
  await question.fill("LYN-DR-02");
  await search.click();
  await expect(page.getByText(/No matching reference/)).toBeVisible();
  await question.fill("Does my warranty cover a dent?");
  await search.click();
  await expect(page.getByRole("heading", { name: /§2.1/ })).toBeVisible();
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(390);
});
