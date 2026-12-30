import { test, expect, type Page } from "@playwright/test";
import { resolve } from "node:path";
import { readFileSync } from "node:fs";

async function claim(page: Page, order = "ORD-65664") {
  await page.getByLabel("Claim order ID").fill(order);
  await page.getByLabel("Reported on").fill("2026-12-28");
  await page
    .getByLabel("What happened?")
    .fill("The front left leg is cracked.");
}
const bill = "Order ID: ORD-65664\nSKU: AAR-01\nOrder date: 2026-12-14";
const submit = (page: Page) =>
  page.getByRole("button", { name: "Run investigation" }).click();
const invoice = (page: Page) => page.getByLabel("Invoice", { exact: true });
const photo = (page: Page) => page.getByLabel("Product photo", { exact: true });
const sample = (page: Page) =>
  page.getByRole("button", { name: "Load sample files" }).click();
const receipt = (text: string) => ({
  name: "invoice.txt",
  mimeType: "text/plain",
  buffer: Buffer.from(text),
});

test("the browser and workspace agree on all 620 routing cases", async ({
  page,
}) => {
  test.setTimeout(120000);
  const examples = JSON.parse(
    readFileSync(resolve(__dirname, "workspace-cases.json"), "utf8"),
  );
  expect(examples).toHaveLength(620);
  await page.goto("./");
  const failures = await page.evaluate(async (cases) => {
    const worker = new Worker("./runtime/policy-worker.mjs", {
      type: "module",
    });
    const failed: string[] = [];
    try {
      for (const row of cases) {
        const actual = await new Promise((resolve, reject) => {
          worker.onerror = () => reject(new Error("Failed to start worker"));
          worker.onmessage = ({ data }) => {
            if (data.error || data.result?.error) {
              reject(new Error(data.error ?? data.result.error));
              return;
            }
            const f = data.result.finding;
            resolve({
              part: f.part,
              issue: f.issue,
              outcome: f.outcome,
              options: f.options.map((o: { kind: string; sku: string }) => [
                o.kind,
                o.sku,
              ]),
              checks: f.checks.map((c: { passed: boolean }) => c.passed),
              followUp: !!f.photo_request,
            });
          };
          worker.postMessage(row.data);
        });
        if (JSON.stringify(actual) !== JSON.stringify(row.expected))
          failed.push(row.data.order);
      }
    } finally {
      worker.terminate();
    }
    return failed;
  }, examples);
  expect(failures).toEqual([]);
});

test("stock modes offer only eligible routes and never bypass a safety review", async ({
  page,
}) => {
  test.setTimeout(90000);
  await page.goto("./");
  await claim(page);
  await page.getByLabel("What happened?").fill("The front leg was missing.");
  await invoice(page).setInputFiles(receipt(bill));
  const result = page.locator(".tour-verdict");
  const stock = page.getByLabel("Simulated stock");
  await stock.selectOption("service");
  await submit(page);
  await expect(result).toContainText("Request manager approval", {
    timeout: 30000,
  });
  await expect(result).toContainText("AAR-FL-03");
  await expect(result).not.toContainText("Exchange exception");
  await stock.selectOption("unit");
  await submit(page);
  await expect(result).toContainText("Exchange exception", { timeout: 20000 });
  await stock.selectOption("empty");
  await submit(page);
  await expect(result).toContainText("Source the original part", {
    timeout: 20000,
  });
  await expect(result).not.toContainText("Exchange exception");
  await page
    .getByLabel("What happened?")
    .fill("The front leg is missing. My hand was cut.");
  await submit(page);
  await expect(result).toContainText("Urgent priority", { timeout: 20000 });
  await expect(result).not.toContainText("Source the original part");
});

test("live CLIP distinguishes files with identical names without transmitting claims", async ({
  page,
  baseURL,
  context,
}) => {
  test.setTimeout(240000);
  const unexpected: string[] = [];
  const urls: string[] = [];
  context.on("request", (request) => {
    const url = request.url();
    urls.push(url);
    // Photo previews use local object URLs. These never leave the browser.
    if (url.startsWith("blob:" + new URL(baseURL!).origin + "/")) return;
    if (
      request.method() !== "GET" ||
      !url.startsWith(baseURL!) ||
      url.includes("/api/") ||
      url.includes("ORD-84167")
    )
      unexpected.push(url);
  });
  await page.goto("./");
  await sample(page);
  await expect(page.getByText("chair-invoice.txt")).toBeVisible();
  expect(
    urls.some((url) => url.includes("/clip-") && url.endsWith(".bin")),
  ).toBe(false);
  await submit(page);
  const result = page.locator(".tour-verdict");
  await expect(result).toContainText("Recommend a part replacement", {
    timeout: 180000,
  });
  await expect(result).toContainText("₹5,840");
  await expect(page.locator(".live-evidence")).toContainText(
    "Crack or broken component",
  );
  await expect(page.getByAltText("Claim evidence")).toBeVisible();
  expect(
    urls.some((url) => url.includes("/clip-") && url.endsWith(".bin")),
  ).toBe(true);
  // A second run must work from the verified cache, even with HTTP cache disabled.
  await context.route("**/*.bin", (route) => route.abort());
  await photo(page).setInputFiles({
    name: "split-leg.webp",
    mimeType: "image/webp",
    buffer: readFileSync(resolve(__dirname, "../public/products/sofa.webp")),
  });
  await expect(result).toHaveCount(0);
  await submit(page);
  await expect(result).toContainText("Specialist review", { timeout: 60000 });
  await expect(page.locator(".live-evidence")).toContainText(
    "Possible product mismatch",
  );
  const split = resolve(__dirname, "../public/products/split.webp");
  const sofa = resolve(__dirname, "../public/products/sofa.webp");
  await photo(page).setInputFiles([split, sofa]);
  await submit(page);
  await expect(result).toContainText("Specialist review", { timeout: 60000 });
  await expect(result).toContainText("At least one view");
  await expect(page.getByAltText("Claim evidence")).toHaveCount(2);
  expect(urls.filter((url) => url.endsWith(".bin"))).toHaveLength(4);
  expect(urls.some((url) => url.endsWith("python_stdlib.zip"))).toBe(false);
  expect(
    urls.filter((url) => url.includes("/python-") && url.endsWith(".bin")),
  ).toHaveLength(1);
  expect(urls.some((url) => url.endsWith("pyodide.asm.wasm"))).toBe(false);
  expect(unexpected).toEqual([]);
});

test("ambiguous photos stay in review without false product alerts", async ({
  page,
}) => {
  test.setTimeout(240000);
  await page.goto("./");
  await claim(page);
  const fixtures = [
    [
      "186",
      "VED-05",
      "Dent or indentation",
      "There is a dent beside the drawer knob.",
    ],
    ["208", "AAR-01", "Hardware visible", "Are all of the fasteners here?"],
    ["191", "LYN-02", "No clear damage", "The desk arrived damaged."],
    ["28", "LYN-02", "Hardware visible", "I cannot find the mounting bolts."],
    [
      "90",
      "VED-05",
      "Dent or indentation",
      "There is a dent in the top panel.",
    ],
    [
      "101",
      "AAR-01",
      "Crack or broken component",
      "The front leg has snapped off.",
    ],
  ];
  for (const [id, sku, label, complaint] of fixtures) {
    await page.locator("select").first().selectOption(sku);
    await page.getByLabel("What happened?").fill(complaint);
    await invoice(page).setInputFiles(receipt(bill.replace("AAR-01", sku)));
    await photo(page).setInputFiles(
      resolve(__dirname, "../../tests/fixtures/vision", id + ".webp"),
    );
    await submit(page);
    const evidence = page.locator(".live-evidence");
    await expect(evidence).toBeVisible({ timeout: 180000 });
    await expect(evidence).toContainText(
      label + " · Needs visual verification",
    );
    await expect(evidence).not.toContainText("Possible product mismatch");
    await expect(page.locator(".tour-verdict")).not.toContainText(
      "Recommend a part replacement",
    );
  }
});

for (const asset of ["python", "stdlib"]) {
  test(`an interrupted ${asset} download can be retried with the same claim`, async ({
    page,
    context,
  }) => {
    test.setTimeout(90000);
    await context.route(
      `**/${asset}-*.bin`,
      (route) => route.fulfill({ status: 200, body: "truncated" }),
      { times: 1 },
    );
    await page.goto("./");
    await claim(page);
    await invoice(page).setInputFiles(receipt(bill));
    await submit(page);
    await expect(page.locator(".live-error")).toContainText("decision rules", {
      timeout: 30000,
    });
    await expect(page.locator(".tour-verdict")).toHaveCount(0);
    await submit(page);
    await expect(page.locator(".tour-verdict")).toContainText(
      "Request evidence",
      { timeout: 45000 },
    );
  });
}

test("mobile visitors can run a sample, edit it and clear the result", async ({
  page,
}) => {
  test.setTimeout(180000);
  await page.setViewportSize({ width: 360, height: 780 });
  const media: string[] = [];
  page.on("request", (r) => {
    if (r.url().endsWith(".mp4")) media.push(r.url());
  });
  await page.goto("./");
  await expect(page.getByRole("link", { name: "Watch demo" })).toHaveAttribute(
    "href",
    "./resolveiq.mp4",
  );
  let photoWorkers = 0;
  page.on("worker", (worker) => {
    if (worker.url().endsWith("/vision-worker.mjs")) photoWorkers++;
  });
  const start = page.getByRole("button", { name: "Run sample" });
  await expect(start).toBeInViewport();
  await start.click();
  const verdict = page.locator(".tour-verdict");
  await expect(verdict).toContainText("₹5,840", { timeout: 135000 });
  await expect(verdict).toBeInViewport();
  await expect(page.getByLabel("Claim order ID")).toHaveValue("ORD-84167");
  await page.getByLabel("Claim order ID").fill("ORD-77777");
  await expect(verdict).toHaveCount(0);
  await submit(page);
  await expect(verdict).toContainText("Specialist review", { timeout: 35000 });
  expect(photoWorkers).toBe(1);
  await page.getByRole("button", { name: "Clear", exact: true }).click();
  await expect(verdict).toHaveCount(0);
  await expect(page.getByLabel("Claim order ID")).toHaveValue("");
  expect(media).toEqual([]);
});

test("a mobile browser without OffscreenCanvas can still analyze a new photo", async ({
  page,
}) => {
  test.setTimeout(180000);
  await page.setViewportSize({ width: 390, height: 844 });
  await page.addInitScript(() => {
    Object.defineProperty(window, "OffscreenCanvas", { value: undefined });
  });
  await page.goto("./");
  await sample(page);
  await expect(page.getByText("chair-invoice.txt")).toBeVisible();
  await photo(page).setInputFiles({
    name: "leg.WEBP",
    mimeType: "",
    buffer: readFileSync(resolve(__dirname, "../public/products/split.webp")),
  });
  await submit(page);
  const verdict = page.locator(".tour-verdict");
  await expect(verdict).toContainText("Recommend a part replacement", {
    timeout: 135000,
  });
  await expect(verdict).toContainText("₹5,840");
  await expect(page.locator(".live-evidence")).toContainText(
    "Crack or broken component",
  );
  await expect(
    page.getByText("Optional second review needs", { exact: false }),
  ).toBeVisible();
  await expect(
    page.getByRole("button", { name: "Review first photo" }),
  ).toHaveCount(0);

  // Enlarging a small detail can change a close call between intact and broken.
  await photo(page).setInputFiles(
    resolve(__dirname, "../../tests/fixtures/vision/101.webp"),
  );
  await submit(page);
  const evidence = page.locator(".live-evidence");
  await expect(evidence).toContainText(
    "Crack or broken component · Needs visual verification",
    { timeout: 30000 },
  );
  await expect(evidence).not.toContainText("Possible product mismatch");
  await expect(verdict).not.toContainText("Recommend a part replacement");
});

test("order summaries preserve the date and ID but cannot supply a missing SKU", async ({
  page,
}) => {
  await page.goto("./");
  await claim(page);
  const summary =
    "Order Summary\nOrder placed July 17, 2026 ~~ Order # ORD-65664\nOrder Summary";
  await invoice(page).setInputFiles(receipt(summary));
  await submit(page);
  const evidence = page.locator(".live-evidence");
  await expect(evidence).toBeVisible({ timeout: 20000 });
  const fields = evidence.locator("dd");
  await expect(fields).toHaveText(["ORD-65664", "Unverified", "2026-07-17"]);
  await expect(page.locator(".tour-verdict")).not.toContainText(
    "Recommend a part replacement",
  );

  await invoice(page).setInputFiles(
    receipt(summary + "\nOrder # ORD-99999\nDate: 2026-07-18"),
  );
  await submit(page);
  await expect(fields).toHaveText(["Unverified", "Unverified", "Unverified"]);
  await expect(page.locator(".tour-verdict")).toContainText(
    "Specialist review",
  );
});

test("a merchant invoice requires a matching SKU and specialist review", async ({
  page,
}) => {
  test.setTimeout(90000);
  await page.goto("./");
  await claim(page);
  await page.locator("select").first().selectOption("BENCH-482-OAK");
  await invoice(page).setInputFiles(receipt(bill));
  await submit(page);
  await expect(page.locator(".live-error")).toContainText(
    "Select a merchant product",
    { timeout: 45000 },
  );
  await invoice(page).setInputFiles(
    receipt(bill.replace("AAR-01", "BENCH-482-OAK")),
  );
  await submit(page);
  await expect(page.locator(".tour-verdict")).toContainText(
    "Specialist review",
    { timeout: 30000 },
  );
  await expect(page.locator(".live-evidence")).toContainText(
    "merchant must confirm",
  );
});

test("a new invoice image goes through OCR and a PDF with no SKU asks for evidence", async ({
  page,
  baseURL,
  context,
}) => {
  test.setTimeout(90000);
  const external: string[] = [];
  context.on("request", (r) => {
    if (
      r.method() !== "GET" ||
      !r.url().startsWith(baseURL!) ||
      r.url().includes("93754")
    )
      external.push(r.url());
  });
  await page.setViewportSize({ width: 360, height: 780 });
  await page.goto("./");
  await claim(page, "ORD-48291");
  const png = await page.evaluate(() => {
    const canvas = document.createElement("canvas");
    canvas.width = 1000;
    canvas.height = 400;
    const c = canvas.getContext("2d")!;
    c.fillStyle = "white";
    c.fillRect(0, 0, 1000, 400);
    c.font = "44px Arial";
    c.fillStyle = "black";
    ["Order ID: ORD-93754", "SKU: AAR-01", "Date: 2026-12-21"].forEach((s, i) =>
      c.fillText(s, 42, 80 + i * 100),
    );
    return canvas.toDataURL().split(",")[1];
  });
  await invoice(page).setInputFiles({
    name: "order.png",
    mimeType: "image/png",
    buffer: Buffer.from(png, "base64"),
  });
  await submit(page);
  const proof = page.locator(".live-evidence");
  await expect(proof).toContainText("English OCR", { timeout: 60000 });
  await expect(proof).toContainText("ORD-93754");
  await expect(proof).toContainText("2026-12-21");
  await invoice(page).setInputFiles(
    resolve(__dirname, "../public/samples/chairs.pdf"),
  );
  await submit(page);
  await expect(proof).toContainText("PDF text", { timeout: 15000 });
  await expect(proof).toContainText("ORD-48291");
  await expect(proof).toContainText("Unverified");
  await expect(page.locator(".tour-verdict")).toContainText(
    "Request evidence",
    { timeout: 20000 },
  );
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(360);
  expect(external).toEqual([]);
});

test("invalid files clear previous evidence and failed inference never replays the sample", async ({
  page,
  context,
}) => {
  await page.goto("./");
  await claim(page);
  await invoice(page).setInputFiles(receipt(bill));
  await submit(page);
  await expect(page.locator(".tour-verdict")).toContainText(
    "Request evidence",
    { timeout: 20000 },
  );
  await invoice(page).setInputFiles(receipt(""));
  await expect(page.locator(".live-error")).toContainText("nonempty");
  await expect(page.locator(".tour-verdict")).toHaveCount(0);
  await invoice(page).setInputFiles({
    name: "too-large.pdf",
    mimeType: "application/pdf",
    buffer: Buffer.alloc(4194305),
  });
  await expect(page.locator(".live-error")).toContainText("4 MB");
  await photo(page).setInputFiles({
    name: "too-large.jpg",
    mimeType: "image/jpeg",
    buffer: Buffer.alloc(8 * 1024 * 1024 + 1),
  });
  await expect(page.locator(".live-error")).toContainText("8 MB");
  await photo(page).setInputFiles({
    name: "unsupported.svg",
    mimeType: "",
    buffer: Buffer.from("<svg/>"),
  });
  await expect(page.locator(".live-error")).toContainText("Unsupported file");
  await photo(page).setInputFiles({
    name: "damaged.webp",
    mimeType: "application/octet-stream",
    buffer: Buffer.from("not a photo"),
  });
  await submit(page);
  await expect(page.locator(".live-error")).toContainText("readable");
  await photo(page).setInputFiles({
    name: "corrupt.jpg",
    mimeType: "image/jpeg",
    buffer: Buffer.from("oops"),
  });
  await submit(page);
  await expect(page.locator(".live-error")).toContainText("readable");
  const file = resolve(__dirname, "../public/products/split.webp");
  await photo(page).setInputFiles([file, file]);
  await submit(page);
  await expect(page.locator(".live-error")).toContainText("distinct photos");
  await context.route("**/clip-*.bin", (r) => r.fulfill({ status: 503 }));
  await sample(page);
  await submit(page);
  await expect(page.locator(".live-error")).toContainText("photo model", {
    timeout: 15000,
  });
  await expect(page.locator(".tour-verdict")).toHaveCount(0);
  await page.getByRole("button", { name: "Clear", exact: true }).click();
  await expect(
    page.getByRole("button", { name: "Run investigation" }),
  ).toBeDisabled();
});
