import { expect, test } from "@playwright/test";

test("photo review is opt-in, cancellable and cannot change a decision", async ({
  page,
  context,
}) => {
  test.setTimeout(180000);
  let attempts = 0;
  const external: string[] = [];
  context.on("request", (request) => {
    if (request.url().includes("huggingface.co")) external.push(request.url());
  });
  await context.route("**/review-worker.mjs", async (route) => {
    attempts++;
    const body =
      attempts === 1
        ? 'self.onmessage = () => self.postMessage({status:"Waiting for review"});'
        : attempts === 2
          ? "self.onmessage = () => self.postMessage({error:true});"
          : `self.onmessage = ({data}) => {
          const ok = data.file.name === "split-leg.webp" &&
            data.context.includes("§2.1") && data.context.includes("365 days") &&
            data.context.includes("Step") && !data.context.includes("ORD-");
          self.postMessage({observation: ok ? "Visible split." : "Missing reference"});
        }`;
    await route.fulfill({ contentType: "text/javascript", body });
  });
  await page.goto("./");
  await page.getByRole("button", { name: "Load sample files" }).click();
  await expect(page.getByText("chair-invoice.txt")).toBeVisible();
  await page.getByRole("button", { name: "Run investigation" }).click();
  const panel = page.getByRole("region", { name: "Optional photo review" });
  await expect(panel).toBeVisible({ timeout: 120000 });
  await expect(panel).toContainText("AAR-FL-01 and §2.1");
  expect(attempts).toBe(0);
  const verdict = page.locator(".tour-verdict");
  const before = await verdict.innerText();
  const draft = await page.locator(".tour-draft").innerText();
  const start = panel.getByRole("button", { name: "Review first photo" });
  await start.click();
  await expect(panel).toContainText("Waiting for review");
  await panel.getByRole("button", { name: "Cancel review" }).click();
  await start.click();
  await expect(panel).toContainText("Photo review is unavailable");
  await start.click();
  await expect(panel).toContainText("Visible split.");
  expect(await verdict.innerText()).toBe(before);
  expect(await page.locator(".tour-draft").innerText()).toBe(draft);
  expect(external).toEqual([]);
  await page.getByLabel("What happened?").fill("A different complaint.");
  await expect(panel).toHaveCount(0);
});

test("the model loader rejects damaged files without sending evidence", async ({
  page,
  context,
}) => {
  const requests: string[] = [];
  await context.route("https://huggingface.co/**", async (route) => {
    const request = route.request();
    requests.push(request.method() + " " + request.url());
    await route.fulfill({
      body: "{}",
      headers: { "Access-Control-Allow-Origin": "*" },
    });
  });
  await page.goto("./");
  const failed = await page.evaluate(async () => {
    const worker = new Worker("./runtime/review-worker.mjs", {
      type: "module",
    });
    try {
      return await new Promise<boolean>((resolve, reject) => {
        worker.onerror = () => reject(new Error("Worker could not start"));
        worker.onmessage = ({ data }) => resolve(data.error);
        worker.postMessage({
          file: new Blob(["private photo"]),
          context: "private reference",
        });
      });
    } finally {
      worker.terminate();
    }
  });
  expect(failed).toBe(true);
  expect(requests.length).toBeGreaterThan(0);
  for (const url of requests) {
    expect(url).toMatch(
      /^GET https:\/\/huggingface\.co\/HuggingFaceTB\/SmolVLM-256M-Instruct\/resolve\/[a-f0-9]{40}\/[a-z_]+\.json$/,
    );
  }
});
