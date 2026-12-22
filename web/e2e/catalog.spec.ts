import path from "node:path";
import { expect, test } from "@playwright/test";

const proof = {
  name: "bench.txt",
  mimeType: "text/plain",
  buffer: Buffer.from(
    "Order ID: TEST-113\nSKU: BENCH-482-OAK\nDate: 2026-01-14",
  ),
};

test("scan multiple products on mobile without creating a case", async ({
  page,
}) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/#test-lab");
  await page.getByRole("button", { name: "Scan invoice" }).click();
  const dialog = page.getByRole("dialog");
  const upload = dialog.getByLabel("Choose invoice", { exact: true });
  await upload.setInputFiles({
    ...proof,
    buffer: Buffer.from("Model: BENCH-482-OAK\nUPC: 012345678902"),
  });
  await expect(
    dialog.getByText("Sample bench in oak", { exact: true }),
  ).toBeVisible();
  await expect(
    dialog.getByText("Sample bench in white", { exact: true }),
  ).toBeVisible();
  await expect(dialog.getByText("No photo", { exact: true })).toHaveCount(2);
  expect(await dialog.evaluate((el) => el.scrollWidth <= el.clientWidth)).toBe(
    true,
  );
  await upload.setInputFiles({
    ...proof,
    buffer: Buffer.from("SKU: BENCH-482-BLUE"),
  });
  await expect(dialog.getByText(/No catalog match/)).toBeVisible();
  await expect(
    dialog.getByText("Sample bench in oak", { exact: true }),
  ).toHaveCount(0);
});

test("select a scanned product and reopen the saved evidence", async ({
  page,
}) => {
  await page.goto("/");
  await page.getByRole("button", { name: "New case" }).click();
  const dialog = page.getByRole("dialog");
  const product = dialog.getByRole("combobox", { name: "Product" });
  const upload = dialog.getByLabel("Invoice", { exact: true });
  await upload.setInputFiles(proof);
  await expect(product).toHaveValue("BENCH-482-OAK");
  await dialog.getByRole("button", { name: "Remove invoice" }).click();
  await expect(product).toHaveValue("AAR-01");
  await upload.setInputFiles({
    ...proof,
    buffer: Buffer.from(
      "Order ID: TEST-113\nModel: BENCH-482-WHT\nModel: BENCH-482-OAK",
    ),
  });
  await expect(product).toHaveValue("");
  await dialog
    .getByRole("listitem")
    .filter({ hasText: "Sample bench in oak" })
    .getByRole("button", { name: "Use this product" })
    .click();
  await expect(product).toHaveValue("BENCH-482-OAK");
  await dialog.getByLabel("Customer name").fill("Demo User");
  await dialog.getByLabel("Order ID").fill("TEST-113");
  await dialog.getByLabel("Customer complaint").fill("A bolt was missing.");
  await dialog.getByRole("button", { name: "Investigate case" }).click();
  const main = page.getByRole("main");
  await expect(
    main.getByRole("heading", { name: "Specialist review" }),
  ).toBeVisible();
  await main.getByRole("button", { name: "View invoice" }).click();
  await expect(
    dialog.getByText("Sample bench in oak", { exact: true }),
  ).toBeVisible();
  await expect(
    dialog.getByText("Sample bench in white", { exact: true }),
  ).toBeVisible();
});

test("scan and compare merchant evidence without a stored reference", async ({
  page,
}) => {
  await page.goto("/#test-lab");
  await page.getByRole("button", { name: "Scan invoice" }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("Choose invoice").setInputFiles(proof);
  await dialog
    .getByLabel("Customer photo")
    .setInputFiles(path.resolve("public/inspection/short.webp"));
  await dialog.getByRole("button", { name: "Compare photo" }).click();
  await expect(
    dialog.getByText("No comparison", { exact: true }),
  ).toBeVisible();
  await expect(
    dialog.getByRole("img", { name: "Submitted photo" }),
  ).toHaveJSProperty("complete", true);
  await dialog.getByRole("button", { name: "Remove customer photo" }).click();
  await expect(dialog.getByText("Photo comparison")).toHaveCount(0);
});
