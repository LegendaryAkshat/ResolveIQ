import { test, expect } from "@playwright/test";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import type { Decision, Measurement } from "./app/decision";

const directory = resolve(__dirname, "../../tests/fixtures/vision");

function examples() {
  const rows = readFileSync(resolve(directory, "labels.csv"), "utf8")
    .trim()
    .split(/\r?\n/)
    .slice(1);
  return rows.map((row) => {
    const [split, id, sku, label, mismatch] = row.split(",");
    const folder =
      split === "development"
        ? resolve(__dirname, "../public/inspection")
        : directory;
    const data = readFileSync(resolve(folder, id + ".webp")).toString("base64");
    return { split, id, sku, label, mismatch: mismatch === "1", data };
  });
}

test("classify the photo benchmark through the public workers", async ({
  page,
}) => {
  test.setTimeout(360000);
  const rows = examples();
  expect(rows).toHaveLength(240);
  await page.goto("./");
  // Keep filenames, splits and labels out of the page and inference workers.
  const predictions = await page.evaluate(
    async (inputs) => {
      const vision = new Worker("./runtime/vision-worker.mjs", {
        type: "module",
      });
      const policy = new Worker("./runtime/policy-worker.mjs", {
        type: "module",
      });

      function run<T>(
        worker: Worker,
        input: unknown,
        transfer: Transferable[] = [],
      ) {
        return new Promise<T>((resolve, reject) => {
          worker.onerror = (event) => reject(new Error(event.message));
          worker.onmessage = ({ data }) => {
            if (data.error || data.result?.error)
              reject(new Error(data.error ?? data.result.error));
            else if (data.result) resolve(data.result);
          };
          worker.postMessage(input, transfer);
        });
      }

      try {
        const results = [];
        const tiesToCheck = new Set(["scratch", "dent"]);
        const path = "./runtime/photo-inputs.mjs";
        const fallback =
          typeof OffscreenCanvas === "undefined" ? await import(path) : null;
        for (const { sku, data } of inputs) {
          const bytes = Uint8Array.from(atob(data), (s) => s.charCodeAt(0));
          const image = await createImageBitmap(
            new Blob([bytes], { type: "image/webp" }),
          );
          let view: Measurement;
          if (fallback) {
            const { views, buffers } = fallback.prepareViews(image);
            image.close();
            view = await run<Measurement>(vision, { views }, buffers);
          } else {
            view = await run<Measurement>(vision, { image }, [image]);
          }
          if (!view.surface || !Number.isFinite(view.surface.damage)) {
            throw new Error("Surface classifier did not return a valid score");
          }
          const claim = {
            sku,
            stock: "catalog",
            notes: "Arrived damaged in shipping.",
            reported: "2026-12-29",
            order: "ORD-51876",
            measurements: [view],
          };
          const decision = await run<Decision>(policy, claim);
          const primary = decision.photos[0];
          if (!primary.mismatch && tiesToCheck.delete(primary.label)) {
            // Exercise each side of a near tie with a matching invoice.
            const tied = await run<Decision>(policy, {
              ...claim,
              document: {
                method: "Text",
                text: `Order ID: ORD-51876\nSKU: ${sku}\nDate: 2026-12-19`,
              },
              measurements: [
                {
                  ...view,
                  surface: {
                    package: 0,
                    scope: 1,
                    damage: 1,
                    types: { dent: 0.48, scratch: 0.49, break: 0.03 },
                  },
                },
              ],
            });
            const photo = tied.photos[0];
            if (
              photo.label !== primary.label ||
              photo.damage ||
              photo.margin !== null ||
              !photo.review?.includes("side-lit") ||
              tied.finding.outcome === "replace"
            ) {
              throw new Error("Tied defects must go to review");
            }
          }
          if (!results.length) {
            // Exercise the exported review rule independently of the photo labels.
            view.surface.package = 100;
            const parcel = await run<Decision>(policy, claim);
            const photo = parcel.photos[0];
            if (
              photo.label !== "unrelated" ||
              photo.mismatch ||
              photo.damage ||
              photo.margin !== null ||
              !photo.review ||
              parcel.finding.outcome === "replace"
            ) {
              throw new Error("Packaging must request fresh evidence");
            }
          }
          results.push(decision.photos[0]);
        }
        if (tiesToCheck.size)
          throw new Error("Missing surface defect fixtures");
        return results;
      } finally {
        vision.terminate();
        policy.terminate();
      }
    },
    rows.map(({ sku, data }) => ({ sku, data })),
  );

  expect(predictions).toHaveLength(rows.length);
  const results = rows.map((r, i) => ({
    split: r.split,
    id: r.id,
    expected: r.label,
    predicted: predictions[i].label,
    wrongProduct: r.mismatch,
    flagged: predictions[i].mismatch,
    strong: predictions[i].damage,
  }));
  for (const split of new Set(results.map((r) => r.split))) {
    const group = results.filter((r) => r.split === split);
    const labels = group
      .filter((r) => r.expected !== r.predicted)
      .map((r) => r.id);
    const comparisons = group
      .filter((r) => r.wrongProduct !== r.flagged)
      .map((r) => r.id);
    console.log(
      split,
      group.length,
      "photos, label errors",
      labels,
      "product errors",
      comparisons,
    );
  }
  // Keep the unseen split distinct and fail on a single regression in either check.
  expect(results.filter((r) => r.split === "unseen")).toHaveLength(16);
  expect(results.filter((r) => r.expected !== r.predicted)).toEqual([]);
  expect(results.filter((r) => r.wrongProduct !== r.flagged)).toEqual([]);
  expect(
    results.filter(
      (r) => r.strong && (r.wrongProduct || r.predicted !== r.expected),
    ),
  ).toEqual([]);
});
