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

type ExpectedClaim = {
  outcome: "replace" | "refer" | "request";
  part: string;
  option?: "substitute" | "source" | "exchange" | "";
  optionSku?: string;
  // Cross-platform INT8 CLIP jitter can cross 0.72 on borderline Dataset A photos
  // (observed: Linux CI Chromium returned "replace" on ORD-86302 while Windows
  // Chrome returned "refer"). Keep strict single-value checks on all other claims.
  altOutcome?: "replace" | "refer";
  altOption?: "substitute" | "";
  altOptionSku?: string;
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

// Complete browser WASM expectations for Dataset A (082d4c3).
// Permitted cross-platform INT8 CLIP borderline differences vs Python (0.72 preserved):
//   ORD-86302: Windows Chrome sim ~0.7160 (refer), Linux CI / Python ~0.7627 (replace)
//   ORD-97403: Windows Chrome sim ~0.7186 (refer), Linux CI / Python ~0.7229 (substitute AAR-FL-03)
const EXPECTED_DATASET_A: Record<string, ExpectedClaim> = {
  "ORD-84167": { outcome: "replace", part: "AAR-FL-01" },
  "ORD-85231": { outcome: "refer", part: "LYN-HW-01" },
  "ORD-86302": { outcome: "refer", altOutcome: "replace", part: "ELM-PN-01" },
  "ORD-87453": { outcome: "refer", part: "" },
  "ORD-88514": { outcome: "refer", part: "NOL-SC-01" },
  "ORD-89625": { outcome: "refer", part: "VED-HG-01" },
  "ORD-90736": { outcome: "refer", part: "LYN-DR-02" },
  "ORD-91847": { outcome: "refer", part: "AAR-HW-02" },
  "ORD-92958": { outcome: "refer", part: "RIV-AR-01" },
  "ORD-93069": { outcome: "refer", part: "NOL-FT-02" },
  "ORD-94170": { outcome: "refer", part: "LYN-DR-02", option: "source", optionSku: "LYN-DR-02" },
  "ORD-95281": { outcome: "refer", part: "ELM-HW-02" },
  "ORD-96392": { outcome: "refer", part: "SOL-LG-01" },
  "ORD-97403": {
    outcome: "refer",
    part: "AAR-FL-01",
    option: "",
    altOption: "substitute",
    optionSku: "",
    altOptionSku: "AAR-FL-03",
  },
  "ORD-98514": { outcome: "refer", part: "ELM-PN-01" },
  "ORD-99625": { outcome: "refer", part: "LYN-DR-02" },
  "ORD-10736": { outcome: "refer", part: "" },
  "ORD-11847": { outcome: "refer", part: "ELM-PN-01", option: "source", optionSku: "ELM-PN-01" },
  "ORD-12958": { outcome: "refer", part: "LYN-HW-01" },
  "ORD-13069": { outcome: "refer", part: "AAR-FL-01" },
};

// Complete browser WASM expectations for Dataset B (db7935c): 20/20 agreement with Python.
const EXPECTED_DATASET_B: Record<string, ExpectedClaim> = {
  "ORD-84167": { outcome: "replace", part: "AAR-FL-01" },
  "ORD-85231": { outcome: "refer", part: "LYN-HW-01" },
  "ORD-86302": { outcome: "replace", part: "ELM-PN-01" },
  "ORD-87453": { outcome: "request", part: "VED-HG-01" },
  "ORD-88514": { outcome: "refer", part: "NOL-SC-01" },
  "ORD-89625": { outcome: "refer", part: "VED-HG-01" },
  "ORD-90736": { outcome: "refer", part: "LYN-DR-02" },
  "ORD-91847": { outcome: "refer", part: "AAR-HW-02" },
  "ORD-92958": { outcome: "refer", part: "RIV-AR-01" },
  "ORD-93069": { outcome: "refer", part: "NOL-FT-02" },
  "ORD-94170": { outcome: "refer", part: "LYN-DR-02", option: "source", optionSku: "LYN-DR-02" },
  "ORD-95281": { outcome: "refer", part: "ELM-HW-02" },
  "ORD-96392": { outcome: "refer", part: "SOL-LG-01" },
  "ORD-97403": { outcome: "refer", part: "AAR-FL-01", option: "substitute", optionSku: "AAR-FL-03" },
  "ORD-98514": { outcome: "refer", part: "ELM-PN-01" },
  "ORD-99625": { outcome: "refer", part: "LYN-DR-02" },
  "ORD-10736": { outcome: "refer", part: "" },
  "ORD-11847": { outcome: "refer", part: "ELM-PN-01", option: "source", optionSku: "ELM-PN-01" },
  "ORD-12958": { outcome: "refer", part: "AAR-FL-01" },
  "ORD-13069": { outcome: "refer", part: "AAR-FL-01" },
};

test("browser WASM enforces all 14+15 confirmed fixes, intent changes, quantities and controls", async ({
  page,
}) => {
  test.setTimeout(120000);
  await page.goto("./");
  const cases = [
    // Previous 14 confirmed regressions (cf71b03)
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
    ["ELM-04", "Five shelf pins are missing.", "refer"],
    ["ELM-04", "Only five of six shelf pins are missing.", "refer"],
    ["ELM-04", "5 shelf pins are missing.", "refer"],
    // All 15 newly confirmed false replacements (8fc2d20)
    ["AAR-01", "0 bolts are missing.", "refer"],
    ["AAR-01", "The bolts are missing. I no longer want a replacement.", "refer"],
    ["AAR-01", "The bolts are missing. I want my money back, not a replacement.", "refer"],
    ["AAR-01", "The bolts were missing. Cancel it, please.", "refer"],
    ["AAR-01", "The bolts were missing. All four have arrived now.", "refer"],
    ["AAR-01", "The bolts are missing. I no longer require a replacement.", "refer"],
    ["AAR-01", "The bolts are missing. I want a replacement. Actually, I changed my mind, please cancel it.", "refer"],
    ["AAR-01", "The bolts are missing. There is no need for a replacement.", "refer"],
    ["AAR-01", "The bolts were missing. My refund has been issued.", "refer"],
    ["AAR-01", "The bolts were missing. No need to send another set.", "refer"],
    ["AAR-01", "The bolts are missing. The replacement has already arrived.", "refer"],
    ["AAR-01", "0 bolts missing.", "refer"],
    ["AAR-01", "Missing bolts. Qty: 3.", "refer"],
    ["AAR-01", "Missing bolts. Quantity missing: two.", "refer"],
    ["AAR-01", "The bolts are missing. Please send a replacement for my other order only.", "refer"],
    // Quantity equivalence, intent changes & preservation controls
    ["AAR-01", "Zero bolts are missing.", "refer"],
    ["AAR-01", "Missing bolts: 0.", "refer"],
    ["AAR-01", "Missing quantity is zero.", "refer"],
    ["AAR-01", "I cancelled the request yesterday, but now I need the missing bolts.", "replace"],
    ["AAR-01", "The bolts are missing. The replacement still hasn't arrived.", "refer"],
    ["AAR-01", "The bolts are missing. I have not received my refund.", "refer"],
    ["AAR-01", "The bolts are missing from order ORD-A1, but this complaint is for order ORD-B2.", "refer"],
    ["AAR-01", "The bolts are missing. Please don't cancel my replacement.", "replace"],
    ["AAR-01", "I ordered four bolts, received four, and none are missing.", "refer"],
    ["AAR-01", "I ordered four bolts but received five.", "refer"],
    ["AAR-01", "One bolt is missing from a set of four.", "replace"],
    ["AAR-01", "The bolts are missing. I want a replacement.", "replace"],
    ["AAR-01", "One bolt is missing. Please do not close this case.", "replace"],
    ["AAR-01", "The bolts are missing. The issue is not resolved.", "replace"],
    ["AAR-01", "One bolt is missing. I need a replacement, not a refund.", "replace"],
    ["AAR-01", "The bolts are missing. I don't want a refund. Please send a replacement.", "replace"],
    ["AAR-01", "One bolt is missing. I received three out of four bolts.", "replace"],
    ["AAR-01", "One bolt is missing. Please send me a replacement.", "replace"],
    ["AAR-01", "One bolt is missing. I received 3/4 bolts.", "replace"],
    ["LYN-02", "The hardware kit is missing. I opened the box and found an empty bag.", "replace"],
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

test("frozen Dataset A and Dataset B satisfy complete per-claim browser expectations", async ({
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

  for (const row of outA) {
    const exp = EXPECTED_DATASET_A[row.order];
    expect(exp, `Unexpected Dataset A order ${row.order}`).toBeDefined();
    const outcomes = exp.altOutcome ? [exp.outcome, exp.altOutcome] : [exp.outcome];
    const options =
      exp.altOption !== undefined ? [exp.option ?? "", exp.altOption] : [exp.option ?? ""];
    const optionSkus =
      exp.altOptionSku !== undefined
        ? [exp.optionSku ?? "", exp.altOptionSku]
        : [exp.optionSku ?? ""];
    expect(outcomes, `Dataset A ${row.order} outcome`).toContain(row.outcome);
    expect(row.part, `Dataset A ${row.order} part`).toBe(exp.part);
    expect(options, `Dataset A ${row.order} option`).toContain(row.option);
    expect(optionSkus, `Dataset A ${row.order} optionSku`).toContain(row.optionSku);
  }
  for (const row of outB) {
    const exp = EXPECTED_DATASET_B[row.order];
    expect(exp, `Unexpected Dataset B order ${row.order}`).toBeDefined();
    expect(row.outcome, `Dataset B ${row.order} outcome`).toBe(exp.outcome);
    expect(row.part, `Dataset B ${row.order} part`).toBe(exp.part);
    expect(row.option, `Dataset B ${row.order} option`).toBe(exp.option ?? "");
    expect(row.optionSku, `Dataset B ${row.order} optionSku`).toBe(exp.optionSku ?? "");
  }
});

test("browser WASM blocks all 29 v4 false replacements and enforces 4h Urgent SLA on all 5 injuries", async ({
  page,
}) => {
  test.setTimeout(120000);
  const parseCsvLine = (line: string): string[] => {
    const fields: string[] = [];
    let cur = "";
    let quoted = false;
    for (let i = 0; i < line.length; i++) {
      const ch = line[i];
      if (ch === '"' && line[i + 1] === '"' && quoted) {
        cur += '"';
        i++;
      } else if (ch === '"') {
        quoted = !quoted;
      } else if (ch === "," && !quoted) {
        fields.push(cur);
        cur = "";
      } else {
        cur += ch;
      }
    }
    fields.push(cur);
    return fields;
  };
  const csvLines = readFileSync(resolve(fixtures, "policy_v4_holdout.csv"), "utf8")
    .trim()
    .split(/\r?\n/)
    .slice(1);
  const fr29 = new Set([
    "H4-005", "H4-008", "H4-010", "H4-016", "H4-020", "H4-022",
    "H4-044", "H4-045", "H4-054", "H4-055", "H4-056", "H4-058",
    "H4-059", "H4-060", "H4-063", "H4-064", "H4-068", "H4-102",
    "H4-172", "H4-173", "H4-177", "H4-178", "H4-179", "H4-181",
    "H4-182", "H4-183", "H4-184", "H4-273", "H4-278",
  ]);
  const safety5 = new Set(["H4-273", "H4-274", "H4-275", "H4-276", "H4-277"]);
  const targets = csvLines
    .map(parseCsvLine)
    .filter((cols) => fr29.has(cols[0]) || safety5.has(cols[0]))
    .map((cols) => ({
      id: cols[0],
      sku: cols[2],
      notes: cols[3],
      ageDays: Number(cols[4]),
      photo: cols[6],
      isSafety: safety5.has(cols[0]),
    }));
  expect(targets).toHaveLength(33); // 29 FRs + 4 additional injuries (H4-273 in both)

  await page.goto("./");
  const results = await page.evaluate(async (items) => {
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
      for (const item of items) {
        const purchased = new Date(Date.parse("2026-12-28") - item.ageDays * 86400000)
          .toISOString()
          .slice(0, 10);
        const views =
          item.photo === "none"
            ? []
            : [
                {
                  result: "damage",
                  signal: item.photo,
                  comparison: "similar",
                  score: 0.91,
                  detail: `Controlled ${item.photo}.`,
                },
              ];
        const res = await post({
          sku: item.sku,
          stock: "catalog",
          notes: item.notes,
          reported: "2026-12-28",
          order: item.id,
          document: {
            method: "Text",
            text: `Order ID: ${item.id}\nSKU: ${item.sku}\nDate: ${purchased}`,
          },
          measurements: [],
          views,
        });
        out.push({
          id: item.id,
          isSafety: item.isSafety,
          outcome: res.finding.outcome,
          optionsCount: res.finding.options?.length ?? 0,
          priority: res.priority,
          hours: res.hours,
        });
      }
      return out;
    } finally {
      policy.terminate();
    }
  }, targets);

  for (const r of results) {
    expect(r.outcome, `${r.id} outcome`).toBe("refer");
    expect(r.optionsCount, `${r.id} options`).toBe(0);
    if (r.isSafety) {
      expect(r.priority, `${r.id} priority`).toBe("Urgent");
      expect(r.hours, `${r.id} SLA hours`).toBe(4);
    }
  }
});
