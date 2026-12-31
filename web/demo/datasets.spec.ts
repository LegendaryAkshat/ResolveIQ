import { expect, test } from "@playwright/test";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import type { Decision, Measurement } from "./app/decision";

type Sample = {
  order: string;
  sku: string;
  notes: string;
  days: number;
  source: number | string;
  stock?: string;
  invoiceOrder?: string;
  invoiceMissing?: string;
};

const fixtures = resolve(__dirname, "../../tests/fixtures");
const loadSamples = (name: string): Sample[] =>
  JSON.parse(
    readFileSync(resolve(fixtures, name), "utf8").replace(/^\uFEFF/, ""),
  );

const loadPhotoBase64 = (source: number | string) => {
  const folder =
    typeof source === "number"
      ? resolve(fixtures, "vision")
      : resolve(__dirname, "../public");
  return readFileSync(resolve(folder, source + ".webp")).toString("base64");
};

test("browser WASM enforces all 14 complaint fixes, minimal pairs and quantity parity", async ({
  page,
}) => {
  test.setTimeout(120000);
  await page.goto("./");
  const cases = [
    ["AAR-01", "The bolts are missing. I don't want a replacement.", "refer"],
    ["LYN-02", "The hardware kit was missing. I no longer need a replacement.", "refer"],
    ["AAR-01", "The bolts were missing. I have them all now.", "refer"],
    ["AAR-01", "The bolts were missing. They were in the box all along.", "refer"],
    ["AAR-01", "The bolts are missing. I don't need replacements.", "refer"],
    ["AAR-01", "The bolts are missing. Please close this case.", "refer"],
    ["LYN-02", "The hardware kit was missing. I already have a replacement.", "refer"],
    ["AAR-01", "The bolts are missing. I do not need a replacement.", "refer"],
    ["AAR-01", "The bolts were missing. The problem is now resolved.", "refer"],
    ["LYN-02", "The hardware kit was missing. It's been found.", "refer"],
    ["AAR-01", "The bolts are missing. I don't need a replacement.", "refer"],
    ["ELM-04", "Five shelf pins are missing.", "refer"],
    ["ELM-04", "Only five of six shelf pins are missing.", "refer"],
    ["ELM-04", "5 shelf pins are missing.", "refer"],
    ["LYN-02", "I located the missing assembly kit tucked inside the cardboard corner.", "refer"],
    ["LYN-02", "The hardware kit is missing. I opened the box and found an empty bag.", "replace"],
    ["AAR-01", "The bolts are missing. I need a replacement.", "replace"],
    ["AAR-01", "The bolts are missing. The issue is not resolved.", "replace"],
    ["AAR-01", "The bolts are missing. Please don't close this case.", "replace"],
    ["AAR-01", "The bolts are missing. I don't want a replacement, I want a refund.", "refer"],
    ["AAR-01", "The bolts are missing. I want a replacement, not a refund.", "replace"],
    ["NOL-03", "My sofa foot arrived cracked. Please refund me instead.", "refer"],
    ["AAR-01", "One bolt is missing. I received 7 out of 8 screws.", "replace"],
    ["AAR-01", "I received all eight screws.", "refer"],
    ["ELM-04", "Only 4 of 5 shelf pins were included. One missing.", "replace"],
    ["AAR-01", "The shelf pin kit is missing.", "refer"],
    ["VED-05", "Two sets of hinges were not supplied. One door hinge is missing.", "refer"],
  ] as const;

  const actual = await page.evaluate(async (items) => {
    const policy = new Worker("./runtime/policy-worker.mjs", { type: "module" });
    const post = (input: unknown) =>
      new Promise<Decision>((resolve, reject) => {
        policy.onerror = (event) => reject(new Error(event.message));
        policy.onmessage = ({ data }) => {
          if (data.error || data.result?.error)
            reject(new Error(data.error ?? data.result.error));
          else if (data.result) resolve(data.result);
        };
        policy.postMessage(input);
      });
    try {
      const out = [];
      for (const [sku, notes] of items) {
        const res = await post({
          sku,
          stock: "catalog",
          notes,
          reported: "2026-12-28",
          order: "ORD-WASM1",
          document: {
            method: "Text",
            text: `Order ID: ORD-WASM1\nSKU: ${sku}\nDate: 2026-12-25`,
          },
          measurements: [],
        });
        out.push(res.finding.outcome);
      }
      return out;
    } finally {
      policy.terminate();
    }
  }, cases);

  cases.forEach(([sku, notes, expected], index) => {
    expect(actual[index], `${sku}: ${notes}`).toBe(expected);
  });
});

test("frozen Dataset A and Dataset B run through browser vision and policy workers", async ({
  page,
}) => {
  test.setTimeout(240000);
  const setA = loadSamples("dataset_a_082d4c3.json").map((s) => ({
    ...s,
    data: loadPhotoBase64(s.source),
  }));
  const setB = loadSamples("dataset_b_db7935c.json").map((s) => ({
    ...s,
    data: loadPhotoBase64(s.source),
  }));
  await page.goto("./");

  const runSet = async (items: (Sample & { data: string })[]) =>
    page.evaluate(async (rows) => {
      const vision = new Worker("./runtime/vision-worker.mjs", { type: "module" });
      const policy = new Worker("./runtime/policy-worker.mjs", { type: "module" });
      const send = <T,>(
        worker: Worker,
        input: unknown,
        transfer: Transferable[] = [],
      ) =>
        new Promise<T>((resolve, reject) => {
          worker.onerror = (event) => reject(new Error(event.message));
          worker.onmessage = ({ data }) => {
            if (data.error || data.result?.error)
              reject(new Error(data.error ?? data.result.error));
            else if (data.result) resolve(data.result);
          };
          worker.postMessage(input, transfer);
        });
      try {
        const out = [];
        for (const item of rows) {
          const bytes = Uint8Array.from(atob(item.data), (c) => c.charCodeAt(0));
          const image = await createImageBitmap(
            new Blob([bytes], { type: "image/webp" }),
          );
          const view = await send<Measurement>(vision, { image }, [image]);
          const purchased = new Date(Date.parse("2026-12-28") - item.days * 86400000)
            .toISOString()
            .slice(0, 10);
          const lines = [
            `Order ID: ${item.invoiceOrder ?? item.order}`,
            `SKU: ${item.sku}`,
          ];
          if (!item.invoiceMissing) lines.push(`Date: ${purchased}`);
          const decision = await send<Decision>(policy, {
            sku: item.sku,
            stock: item.stock ?? "catalog",
            notes: item.notes,
            reported: "2026-12-28",
            order: item.order,
            document: { method: "Text", text: lines.join("\n") },
            measurements: [view],
          });
          out.push({
            order: item.order,
            outcome: decision.finding.outcome,
            part: decision.finding.part ?? "",
            option: decision.finding.options?.[0]?.kind ?? "",
            optionSku: decision.finding.options?.[0]?.sku ?? "",
            similarity: decision.photos[0]?.similarity ?? null,
          });
        }
        return out;
      } finally {
        vision.terminate();
        policy.terminate();
      }
    }, items);

  const outA = await runSet(setA);
  const outB = await runSet(setB);
  expect(outA).toHaveLength(20);
  expect(outB).toHaveLength(20);

  console.log("DATASET_A_BROWSER=" + JSON.stringify(outA));
  console.log("DATASET_B_BROWSER=" + JSON.stringify(outB));

  const mapA = Object.fromEntries(outA.map((r) => [r.order, r]));
  const mapB = Object.fromEntries(outB.map((r) => [r.order, r]));

  // Dataset A: text/policy improvements match Python; mandatory referrals preserved.
  expect(mapA["ORD-85231"].part).toBe("LYN-HW-01");
  expect(mapA["ORD-93069"].part).toBe("NOL-FT-02");
  expect(mapA["ORD-95281"].part).toBe("ELM-HW-02");
  expect(mapA["ORD-95281"].outcome).toBe("refer");
  expect(mapA["ORD-99625"].part).toBe("LYN-DR-02");
  expect(mapA["ORD-99625"].outcome).toBe("refer");
  for (const ord of ["ORD-96392", "ORD-98514", "ORD-10736", "ORD-13069"]) {
    expect(mapA[ord].outcome).toBe("refer");
  }

  // Dataset B: full outcome parity with Python.
  expect(mapB["ORD-84167"].outcome).toBe("replace");
  expect(mapB["ORD-86302"].outcome).toBe("replace");
  expect(mapB["ORD-87453"].outcome).toBe("request");
  expect(mapB["ORD-97403"].optionSku).toBe("AAR-FL-03");
  expect(mapB["ORD-94170"].option).toBe("source");
  expect(mapB["ORD-11847"].option).toBe("source");
  for (const ord of ["ORD-96392", "ORD-98514", "ORD-10736", "ORD-12958", "ORD-13069"]) {
    expect(mapB[ord].outcome).toBe("refer");
  }
});
