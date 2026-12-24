import { expect, test } from "@playwright/test";
import path from "node:path";

test("a reviewer can correct a photo without starting a new claim", async ({
  page,
}) => {
  await page.goto("/");
  const main = page.getByRole("main");
  const dialog = page.getByRole("dialog");
  await page.getByRole("button", { name: "New case" }).click();
  const mixup = dialog.getByRole("button", { name: "Photo mix-up" });
  const workspace = await (await page.request.get("/api/workspace")).json();
  if (!workspace.vision) {
    await expect(mixup).toHaveCount(0);
    await expect(dialog.getByText(/Photo analysis is offline/)).toBeVisible();
    return;
  }

  await mixup.click();
  const order = await dialog.getByLabel("Order ID").inputValue();
  await dialog.getByRole("button", { name: "Investigate case" }).click();
  await expect(main.getByText("Possible wrong product")).toBeVisible({
    timeout: 15000,
  });
  const approve = main.getByRole("button", { name: "Approve replacement" });
  await expect(approve).toHaveCount(0);
  await main.getByRole("button", { name: "Request new photo" }).click();
  await expect(dialog.getByText(/front leg for order/)).toContainText(order);
  await dialog.getByRole("button", { name: "Request new photo" }).click();
  await expect(main.getByText("Waiting for a new photo")).toBeVisible();
  await expect(main.getByRole("button", { name: "Add evidence" })).toHaveCount(
    0,
  );
  await expect(approve).toHaveCount(0);
  await main.getByRole("button", { name: "Add new photo" }).click();
  const recheck = dialog.getByRole("button", { name: "Recheck photo" });
  await expect(recheck).toBeDisabled();
  await dialog
    .getByLabel("New product photo")
    .setInputFiles(path.resolve("public/inspection/sofa.webp"));
  await recheck.click();
  await expect(dialog.getByRole("alert")).toHaveText(/already on file/);
  await dialog.getByRole("button", { name: "Remove new photo" }).click();
  await dialog.getByRole("button", { name: "Use sample chair photo" }).click();
  await recheck.click();

  await expect(approve).toBeVisible();
  await main.getByRole("button", { name: "View invoice" }).click();
  await expect(dialog.getByText(order, { exact: true })).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(main.getByText("5 of 5 checks passed")).toBeVisible();
  await page.reload();
  const original = main.getByRole("button", {
    name: /Original photo.*Possible wrong product/,
  });
  await expect(original).toBeVisible();
  await expect(
    main.getByRole("button", { name: /Current photo.*Visually similar/ }),
  ).toBeVisible();
  await original.click();
  await expect(dialog.getByText(/Replaced .*Escalated/)).toBeVisible();
  await expect(dialog.getByRole("img")).toHaveJSProperty("complete", true);
  expect(
    await dialog
      .getByRole("img")
      .evaluate((img) => (img as HTMLImageElement).naturalWidth),
  ).toBeGreaterThan(0);
  await page.keyboard.press("Escape");
  await main.getByRole("button", { name: "History" }).click();
  await expect(dialog.getByText("Photo request prepared")).toBeVisible();
  await expect(dialog.getByText("Evidence reviewed")).toBeVisible();
  await page.keyboard.press("Escape");
  await page.setViewportSize({ width: 390, height: 844 });
  await page.getByRole("button", { name: /Nina Shah/ }).click();
  await expect(original).toBeVisible();
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(390);
});
