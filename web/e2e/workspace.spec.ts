import { expect, test } from "@playwright/test";
import path from "node:path";

const chairs = path.resolve("public/samples/chairs.pdf");

test("a reviewer checks evidence, edits a draft and reserves one part", async ({
  page,
}) => {
  await page.goto("/");
  const main = page.getByRole("main");
  await page.getByRole("button", { name: /Cracked front leg/ }).click();
  await expect(
    main.getByRole("heading", { name: "Cracked front leg" }),
  ).toBeVisible();
  await page.getByText("Within warranty").click();
  await expect(main.getByText("Warranty §2.1")).toBeVisible();
  await page.getByRole("button", { name: "View invoice" }).click();
  const dialog = page.getByRole("dialog");
  await expect(dialog.getByText("ORD-48291")).toBeVisible();
  await page.keyboard.press("Escape");
  await page.getByRole("button", { name: "Edit reply" }).click();
  await dialog
    .getByRole("textbox")
    .fill("Hi Priya, could you confirm your delivery address?");
  await dialog.getByRole("button", { name: "Save reply" }).click();
  await expect(main.getByText(/Hi Priya, could/)).toBeVisible();
  await main.getByRole("button", { name: "Approve replacement" }).click();
  await dialog.getByRole("button", { name: "Approve replacement" }).click();
  await expect(main.getByText("11 in stock")).toBeVisible();
  await page.reload();
  await page.getByRole("button", { name: /Cracked front leg/ }).click();
  await expect(main.getByText("Replacement approved")).toBeVisible();
  await main.getByRole("button", { name: "History" }).click();
  await expect(dialog.getByText(/Reserved 1/)).toBeVisible();
});

test("load a new example, escalate it, then look up the part", async ({
  page,
}) => {
  await page.goto("/");
  await page.getByRole("button", { name: "New case" }).click();
  await page.getByRole("button", { name: "Load example" }).click();
  await page.getByRole("button", { name: "Investigate case" }).click();
  const main = page.getByRole("main");
  await expect(main.getByText("Replace hardware kit")).toBeVisible();
  await main.getByRole("button", { name: "Escalate" }).click();
  await page
    .getByRole("textbox", { name: "Reason for escalation" })
    .fill("Confirm delivery location");
  await page.getByRole("button", { name: "Escalate case" }).click();
  await expect(
    main.getByRole("heading", { name: "Specialist review", exact: true }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Inventory" }).click();
  await page.getByRole("textbox").fill("LYN-HW-01");
  await expect(page.getByText("Lynx Writing Desk")).toBeVisible();
  await expect(page.getByText("Aarhus Dining Chair")).toHaveCount(0);
});

test("phone layout supports search, case review and return to inbox", async ({
  page,
}) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/");
  await page.getByRole("textbox", { name: "Search cases" }).fill("Arjun");
  await page.getByRole("button", { name: /Arjun Kapoor/ }).click();
  await expect(page.getByText("Request more evidence")).toBeVisible();
  await expect(
    page.getByRole("button", { name: "Approve replacement" }),
  ).toHaveCount(0);
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(390);
  await page.getByRole("button", { name: "Back to inbox" }).click();
  await expect(
    page.getByRole("button", { name: /Arjun Kapoor/ }),
  ).toBeVisible();
});

test("a late invoice reopens the original review", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: "New case" }).click();
  await page.getByLabel("Customer name").fill("Demo User");
  await page.getByLabel("Order ID").fill("TEST-890");
  await page
    .getByLabel("Customer complaint")
    .fill("The hardware kit is missing.");
  await page.getByRole("button", { name: "Investigate case" }).click();
  await page.getByRole("button", { name: "Add evidence" }).click();
  const bill = [
    "Order ID: TEST-890",
    "SKU: AAR-01",
    "Date: " + new Date().toISOString().slice(0, 10),
  ].join("\n");
  await page
    .getByRole("dialog")
    .locator("input[name=invoice]")
    .setInputFiles({
      name: "order.txt",
      mimeType: "text/plain",
      buffer: Buffer.from(bill),
    });
  await page.getByRole("button", { name: "Recheck evidence" }).click();
  await expect(page.getByText("Replace hardware kit")).toBeVisible();
  await page.getByRole("button", { name: "History" }).click();
  await expect(
    page.getByRole("dialog").getByText("Evidence reviewed"),
  ).toBeVisible();
});

test("preview, remove and save a PDF without treating item codes as proof", async ({
  page,
}) => {
  await page.goto("/");
  await page.getByRole("button", { name: "New case" }).click();
  const dialog = page.getByRole("dialog");
  const upload = dialog.getByLabel("Invoice", { exact: true });
  const items = dialog.getByRole("region", { name: "Extracted items" });
  await upload.setInputFiles(chairs);
  await expect(items.getByRole("listitem")).toHaveCount(2);
  await expect(items.getByText("Green chair")).toBeVisible();
  await dialog.getByRole("button", { name: "Remove invoice" }).click();
  await expect(items).toHaveCount(0);

  await dialog.getByLabel("Customer name").fill("Demo Customer");
  await dialog.getByLabel("Order ID").fill("ORD-48291");
  await dialog.getByLabel("Customer complaint").fill("The bolts are missing.");
  await upload.setInputFiles(chairs);
  await expect(items.getByText("Model MX-204")).toBeVisible();
  await dialog.getByRole("button", { name: "Investigate case" }).click();
  const main = page.getByRole("main");
  await expect(main.getByText("Invoice needs verification")).toBeVisible();
  await main.getByRole("button", { name: "View invoice" }).click();
  await expect(items.getByRole("listitem")).toHaveCount(2);
  await expect(items.getByText("Blue chair")).toBeVisible();
  await expect(dialog.getByText("ORD-48291")).toBeVisible();
});
