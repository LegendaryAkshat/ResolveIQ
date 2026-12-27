import { expect, test, type Page } from "@playwright/test";

async function newClaim(page: Page) {
  await page.goto("/");
  await page.getByRole("button", { name: "New case" }).click();
  const modal = page.getByRole("dialog");
  await modal.getByRole("button", { name: "Load example" }).click();
  await modal.getByRole("button", { name: "Investigate case" }).click();
  await expect(
    page
      .getByRole("main")
      .getByRole("button", { name: "Compose", exact: true }),
  ).toBeVisible();
  return modal;
}

test("compose a grounded draft and log contact separately from saving it", async ({
  page,
}) => {
  const dialog = await newClaim(page);
  const main = page.getByRole("main");
  await main.getByRole("button", { name: "Compose", exact: true }).click();
  await expect(dialog.getByLabel("Message")).toHaveValue(
    /reviewing a replacement/,
  );
  await dialog.getByLabel("Channel").selectOption("Chat");
  await expect(dialog.getByLabel("Message")).toHaveValue(/update on order/);
  await dialog.getByLabel("Tone").selectOption("Formal");
  await expect(dialog.getByLabel("Message")).toHaveValue(/^Dear/);
  await dialog
    .getByLabel("Message")
    .fill("Thanks, we will check the hardware kit.");
  await dialog.getByRole("button", { name: "Save draft" }).click();
  await expect(
    main.getByText("Thanks, we will check the hardware kit."),
  ).toBeVisible();
  await main.getByRole("button", { name: "Conversation", exact: true }).click();
  await expect(dialog.getByText("Original complaint")).toBeVisible();
  await dialog.getByRole("button", { name: "Log outgoing" }).click();
  await dialog
    .getByLabel("Message sent")
    .fill("We are checking the hardware kit.");
  await dialog.getByLabel("Next customer follow-up").selectOption("4");
  await dialog.getByRole("button", { name: "Record message" }).click();
  await expect(dialog).toBeVisible();
  await dialog.getByRole("checkbox").check();
  await dialog.getByRole("button", { name: "Record message" }).click();
  await expect(main.getByRole("button", { name: /Follow up ·/ })).toBeVisible();
  await page.reload();
  await main.getByRole("button", { name: /Conversation \(1\)/ }).click();
  await expect(
    dialog.getByText("We are checking the hardware kit."),
  ).toBeVisible();
  await page.keyboard.press("Escape");
  await main.getByRole("button", { name: /Follow up ·/ }).click();
  await dialog.getByRole("button", { name: "Cancel reminder" }).click();
  await expect(
    main.getByRole("button", { name: "Schedule follow-up" }),
  ).toBeVisible();
});

test("an incoming safety concern requires manager review on mobile", async ({
  page,
}) => {
  await page.setViewportSize({ width: 390, height: 844 });
  const dialog = await newClaim(page);
  const main = page.getByRole("main");
  await main.getByRole("button", { name: "Conversation", exact: true }).click();
  await dialog.getByRole("button", { name: "Log incoming" }).click();
  await dialog
    .getByLabel("Customer message")
    .fill("I fell while assembling the desk.");
  await dialog.getByRole("checkbox").check();
  await dialog.getByRole("button", { name: "Record message" }).click();
  await expect(main.getByText(/Safety concern · Manager review/)).toBeVisible();
  await main.getByRole("button", { name: "Review reply" }).click();
  await dialog.getByLabel("Review note").fill("Reviewed with service lead.");
  await dialog.getByLabel("Manager code").fill("wrong");
  await dialog.getByRole("button", { name: "Mark reviewed" }).click();
  await expect(dialog.getByRole("alert")).toContainText("manager code");
  await dialog.getByLabel("Manager code").fill("playwright-only");
  await dialog.getByRole("button", { name: "Mark reviewed" }).click();
  await expect(dialog).not.toBeVisible();
  await expect(main.getByRole("button", { name: "Review reply" })).toHaveCount(
    0,
  );
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(390);
});

test("case assistant answers with citations and has no cross-case chat", async ({
  page,
}) => {
  const dialog = await newClaim(page);
  const open = page.getByRole("button", { name: "Investigation assistant" });
  await open.click();
  await dialog.getByRole("button", { name: "Which policy applies?" }).click();
  await expect(dialog.getByText(/14 days of purchase/)).toBeVisible();
  await dialog.getByRole("button", { name: /§2.2/ }).click();
  await expect(
    page.getByRole("dialog", { name: "Warranty policy" }),
  ).toBeVisible();
  await page.keyboard.press("Escape");
  await dialog.getByLabel("Ask about this case").fill("Approve this order");
  await dialog.getByRole("button", { name: "Ask question" }).click();
  await expect(dialog.getByText(/No changes were made/)).toBeVisible();
  await page.keyboard.press("Escape");
  await page
    .getByRole("button", { name: /Cracked front leg/ })
    .first()
    .click();
  await open.click();
  await expect(dialog.getByText(/No changes were made/)).toHaveCount(0);
  await dialog
    .getByLabel("Ask about this case")
    .fill("Which assembly guide step?");
  await dialog.getByRole("button", { name: "Ask question" }).click();
  await expect(dialog.getByText(/wooden supports/)).toBeVisible();
});
