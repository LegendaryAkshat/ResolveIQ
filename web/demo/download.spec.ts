import { expect, test } from "@playwright/test";

// Use a tiny real gzip stream so transport tests never download the 69 MB model.
test("partial responses resume, restart on a full reply and fail closed on bad ranges", async ({
  page,
}) => {
  test.setTimeout(60000);
  await page.goto("./");
  const result = await page.evaluate(async () => {
    const path = "./runtime/compressed.mjs";
    const { unpack } = await import(path);
    const original = new TextEncoder().encode("model weights for the test");
    const body = new Response(original).body!.pipeThrough(
      new CompressionStream("gzip"),
    );
    const packed = new Uint8Array(await new Response(body).arrayBuffer());
    const hash = new Uint8Array(
      await crypto.subtle.digest("SHA-256", original),
    );
    const asset = {
      bytes: original.length,
      packedSize: packed.length,
      sha256: Array.from(hash, (b) => b.toString(16).padStart(2, "0")).join(""),
    };
    const outcomes = [];
    for (const mode of [
      "resume",
      "restart",
      "bad-range",
      "offline",
      "corrupt",
      "cached",
      "stall",
      "private",
    ]) {
      const file = "test-" + mode + ".bin";
      const url = new URL(file, location.href);
      const cache = await caches.open("resolveiq-vision");
      if (mode === "private")
        Object.defineProperty(window, "caches", {
          get() {
            throw new DOMException("Storage blocked", "SecurityError");
          },
        });
      if (mode === "cached")
        await cache.put(url, new Response("damaged cache entry"));
      const requests: string[] = [];
      window.fetch = async (_, options) => {
        requests.push(new Headers(options?.headers).get("Range") ?? "full");
        if (mode === "offline") return new Response(null, { status: 503 });
        if (mode === "stall" && requests.length === 1) {
          return new Promise<Response>((_, reject) => {
            options!.signal!.addEventListener("abort", () =>
              reject(new DOMException("Network stalled", "AbortError")),
            );
          });
        }
        if (["cached", "corrupt", "stall", "private"].includes(mode))
          return new Response(packed);
        if (requests.length === 1) return new Response(packed.slice(0, 13));
        if (mode === "restart") return new Response(packed);
        const start = mode === "bad-range" ? 12 : 13;
        return new Response(packed.slice(start), {
          status: 206,
          headers: {
            "Content-Range": `bytes ${start}-${packed.length - 1}/${packed.length}`,
          },
        });
      };
      const expected = mode === "corrupt" ? "0".repeat(64) : asset.sha256;
      const ok = await unpack({ ...asset, file, sha256: expected }).then(
        (bytes: Uint8Array) => String(bytes) === String(original),
        () => false,
      );
      outcomes.push([mode, ok, requests, !!(await cache.match(url))]);
    }
    return outcomes;
  });
  expect(result).toEqual([
    ["resume", true, ["full", "bytes=13-"], true],
    ["restart", true, ["full", "bytes=13-"], true],
    ["bad-range", false, ["full", "bytes=13-", "bytes=13-"], false],
    ["offline", false, ["full", "full", "full"], false],
    ["corrupt", false, ["full"], false],
    ["cached", true, ["full"], true],
    ["stall", true, ["full", "full"], true],
    ["private", true, ["full"], false],
  ]);
});

test("mobile actions wait for hydration and cancellation clears the pending run", async ({
  page,
  context,
}) => {
  await page.setViewportSize({ width: 360, height: 780 });
  let release!: () => void;
  const paused = new Promise<void>((resolve) => {
    release = resolve;
  });
  await context.route("**/_next/**/*.js*", async (route) => {
    await paused;
    await route.continue();
  });
  await page.goto("./", { waitUntil: "commit" });
  const sample = page.getByRole("button", { name: "Run sample" });
  await expect(sample).toBeDisabled();
  await expect(page.getByLabel("Claim order ID")).toBeDisabled();
  release();
  let modelRequests = 0;
  let resume!: () => void;
  const pending = new Promise<void>((resolve) => {
    resume = resolve;
  });
  await context.route("**/clip-*.bin", async (route) => {
    modelRequests++;
    if (modelRequests > 1) await pending;
    await route.fulfill({ status: 503 });
  });
  await sample.click();
  await expect(page.locator(".live-status")).toContainText("Reconnecting");
  await page.getByRole("button", { name: "Cancel", exact: true }).click();
  resume();
  await expect(sample).toBeEnabled();
  await expect(
    page.locator(".live-error, .tour-verdict, .live-status"),
  ).toHaveCount(0);
  expect(modelRequests).toBeLessThan(3);
  await expect(page.getByLabel("Claim order ID")).toHaveValue("ORD-84167");
});

test("mobile investigations can progress past three minutes but a frozen worker times out", async ({
  page,
  context,
}) => {
  await page.clock.install();
  await context.route("**/policy-worker.mjs", (route) =>
    route.fulfill({
      contentType: "text/javascript",
      body: "self.onmessage = () => self.postMessage({ready: true});",
    }),
  );
  await context.route("**/vision-worker.mjs", (route) =>
    route.fulfill({
      contentType: "text/javascript",
      body: 'self.onmessage = () => self.postMessage({progress: "10%"});',
    }),
  );
  await page.goto("./");
  const sample = page.getByRole("button", { name: "Run sample" });
  const status = page.locator(".live-status");
  await sample.click();
  await expect(status).toContainText("10%");
  const worker = page
    .workers()
    .find((w) => w.url().endsWith("/vision-worker.mjs"))!;
  await page.clock.fastForward(110000);
  await worker.evaluate(() => self.postMessage({ progress: "60%" }));
  await expect(status).toContainText("60%");
  await page.clock.fastForward(110000);
  await expect(status).toContainText("60%");
  await expect(sample).toBeDisabled();
  await page.clock.fastForward(71000);
  await expect(page.locator(".live-error")).toContainText("timed out");
  await expect(page.locator(".tour-verdict")).toHaveCount(0);
  await expect(sample).toBeEnabled();
  await expect(page.getByLabel("Claim order ID")).toHaveValue("ORD-84167");
});
