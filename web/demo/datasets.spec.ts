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

type AllowedOutcome = {
  outcome: "replace" | "refer" | "request";
  option?: "substitute" | "source" | "exchange" | "";
  optionSku?: string;
};

type ExpectedClaim = {
  part: string;
  // Cross-platform INT8 CLIP jitter can cross 0.72 on borderline Dataset A photos.
  // Validate (outcome, option, optionSku) as consistent tuples so incompatible
  // mixes (e.g. outcome="replace" with option="substitute") always fail.
  allowed: AllowedOutcome[];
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
  "ORD-84167": { part: "AAR-FL-01", allowed: [{ outcome: "replace" }] },
  "ORD-85231": { part: "LYN-HW-01", allowed: [{ outcome: "refer" }] },
  "ORD-86302": {
    part: "ELM-PN-01",
    allowed: [{ outcome: "refer" }, { outcome: "replace" }],
  },
  "ORD-87453": { part: "", allowed: [{ outcome: "refer" }] },
  "ORD-88514": { part: "NOL-SC-01", allowed: [{ outcome: "refer" }] },
  "ORD-89625": { part: "VED-HG-01", allowed: [{ outcome: "refer" }] },
  "ORD-90736": { part: "LYN-DR-02", allowed: [{ outcome: "refer" }] },
  "ORD-91847": { part: "AAR-HW-02", allowed: [{ outcome: "refer" }] },
  "ORD-92958": { part: "RIV-AR-01", allowed: [{ outcome: "refer" }] },
  "ORD-93069": { part: "NOL-FT-02", allowed: [{ outcome: "refer" }] },
  "ORD-94170": {
    part: "LYN-DR-02",
    allowed: [{ outcome: "refer", option: "source", optionSku: "LYN-DR-02" }],
  },
  "ORD-95281": { part: "ELM-HW-02", allowed: [{ outcome: "refer" }] },
  "ORD-96392": { part: "SOL-LG-01", allowed: [{ outcome: "refer" }] },
  "ORD-97403": {
    part: "AAR-FL-01",
    allowed: [
      { outcome: "refer", option: "", optionSku: "" },
      { outcome: "refer", option: "substitute", optionSku: "AAR-FL-03" },
    ],
  },
  "ORD-98514": { part: "ELM-PN-01", allowed: [{ outcome: "refer" }] },
  "ORD-99625": { part: "LYN-DR-02", allowed: [{ outcome: "refer" }] },
  "ORD-10736": { part: "", allowed: [{ outcome: "refer" }] },
  "ORD-11847": {
    part: "ELM-PN-01",
    allowed: [{ outcome: "refer", option: "source", optionSku: "ELM-PN-01" }],
  },
  "ORD-12958": { part: "LYN-HW-01", allowed: [{ outcome: "refer" }] },
  "ORD-13069": { part: "AAR-FL-01", allowed: [{ outcome: "refer" }] },
};

// Complete browser WASM expectations for Dataset B (db7935c): 20/20 agreement with Python.
const EXPECTED_DATASET_B: Record<string, ExpectedClaim> = {
  "ORD-84167": { part: "AAR-FL-01", allowed: [{ outcome: "replace" }] },
  "ORD-85231": { part: "LYN-HW-01", allowed: [{ outcome: "refer" }] },
  "ORD-86302": { part: "ELM-PN-01", allowed: [{ outcome: "replace" }] },
  "ORD-87453": { part: "VED-HG-01", allowed: [{ outcome: "request" }] },
  "ORD-88514": { part: "NOL-SC-01", allowed: [{ outcome: "refer" }] },
  "ORD-89625": { part: "VED-HG-01", allowed: [{ outcome: "refer" }] },
  "ORD-90736": { part: "LYN-DR-02", allowed: [{ outcome: "refer" }] },
  "ORD-91847": { part: "AAR-HW-02", allowed: [{ outcome: "refer" }] },
  "ORD-92958": { part: "RIV-AR-01", allowed: [{ outcome: "refer" }] },
  "ORD-93069": { part: "NOL-FT-02", allowed: [{ outcome: "refer" }] },
  "ORD-94170": {
    part: "LYN-DR-02",
    allowed: [{ outcome: "refer", option: "source", optionSku: "LYN-DR-02" }],
  },
  "ORD-95281": { part: "ELM-HW-02", allowed: [{ outcome: "refer" }] },
  "ORD-96392": { part: "SOL-LG-01", allowed: [{ outcome: "refer" }] },
  "ORD-97403": {
    part: "AAR-FL-01",
    allowed: [{ outcome: "refer", option: "substitute", optionSku: "AAR-FL-03" }],
  },
  "ORD-98514": { part: "ELM-PN-01", allowed: [{ outcome: "refer" }] },
  "ORD-99625": { part: "LYN-DR-02", allowed: [{ outcome: "refer" }] },
  "ORD-10736": { part: "", allowed: [{ outcome: "refer" }] },
  "ORD-11847": {
    part: "ELM-PN-01",
    allowed: [{ outcome: "refer", option: "source", optionSku: "ELM-PN-01" }],
  },
  "ORD-12958": { part: "AAR-FL-01", allowed: [{ outcome: "refer" }] },
  "ORD-13069": { part: "AAR-FL-01", allowed: [{ outcome: "refer" }] },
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
    expect(row.part, `Dataset A ${row.order} part`).toBe(exp.part);
    const actualTuple = {
      outcome: row.outcome,
      option: row.option,
      optionSku: row.optionSku,
    };
    const allowedTuples = exp.allowed.map((a) => ({
      outcome: a.outcome,
      option: a.option ?? "",
      optionSku: a.optionSku ?? "",
    }));
    expect(
      allowedTuples,
      `Dataset A ${row.order} tuple (sim=${row.similarity})`,
    ).toContainEqual(actualTuple);
  }
  for (const row of outB) {
    const exp = EXPECTED_DATASET_B[row.order];
    expect(exp, `Unexpected Dataset B order ${row.order}`).toBeDefined();
    expect(row.part, `Dataset B ${row.order} part`).toBe(exp.part);
    const allowed = exp.allowed[0];
    expect(
      { outcome: row.outcome, option: row.option, optionSku: row.optionSku },
      `Dataset B ${row.order} tuple`,
    ).toEqual({
      outcome: allowed.outcome,
      option: allowed.option ?? "",
      optionSku: allowed.optionSku ?? "",
    });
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
          manager: res.manager,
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
      expect(r.manager, `${r.id} manager`).toBe(true);
      expect(r.hours, `${r.id} SLA hours`).toBe(4);
    }
  }
});

test("browser WASM blocks all 26 v5 false replacements and enforces full safety contract with faithful original evidence", async ({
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
  const csvAll = readFileSync(resolve(fixtures, "policy_v5_holdout.csv"), "utf8")
    .trim()
    .split(/\r?\n/);
  const headers = parseCsvLine(csvAll[0]);
  const col = (name: string) => headers.indexOf(name);
  const annotations = JSON.parse(
    readFileSync(resolve(fixtures, "policy_v5_annotations.json"), "utf8"),
  ) as { safety_incidents: Record<string, string> };
  const safety23 = new Set(Object.keys(annotations.safety_incidents));
  expect(safety23.size).toBe(23);
  const fr26 = new Set([
    "V5-016", "V5-054", "V5-106", "V5-112", "V5-114", "V5-146", "V5-149", "V5-157",
    "V5-189", "V5-199", "V5-223", "V5-226", "V5-227", "V5-229", "V5-231", "V5-232",
    "V5-235", "V5-237", "V5-239", "V5-242", "V5-243", "V5-415", "V5-423", "V5-427",
    "V5-474", "V5-475",
  ]);

  const buildV5Invoice = (id: string, sku: string, mode: string, ageDays: number) => {
    if (mode === "absent") return { method: "No invoice", text: "" };
    const invOrder = mode === "order_mismatch" ? "ORD-MISS88" : id;
    const invSku = mode === "sku_mismatch" ? (sku === "AAR-01" ? "LYN-02" : "AAR-01") : sku;
    const purchased = new Date(Date.parse("2026-12-28") - ageDays * 86400000)
      .toISOString()
      .slice(0, 10);
    const lines = mode === "missing_order" ? [] : [`Order ID: ${invOrder}`];
    if (mode !== "missing_sku") lines.push(`SKU: ${invSku}`);
    if (mode === "ambiguous_date") lines.push("Date: 06/07/2026");
    else if (mode !== "missing_date") lines.push(`Date: ${purchased}`);
    return { method: "Text", text: lines.join("\n") };
  };

  const buildV5Views = (mode: string) => {
    if (mode === "none") return [];
    if (mode === "uncertain") {
      return [{ result: "unclear", signal: "uncertain", comparison: "uncertain", score: 0.45, detail: "Uncertain photo." }];
    }
    if (mode === "mismatch") {
      return [{ result: "damage", signal: "break", comparison: "mismatch", score: 0.88, detail: "Different product." }];
    }
    if (mode === "intact") {
      return [{ result: "unclear", signal: "intact", comparison: "similar", score: 0.84, detail: "Surface intact." }];
    }
    if (mode === "multiview_conflict") {
      return [
        { result: "damage", signal: "scratch", comparison: "similar", score: 0.89, detail: "Scratch view." },
        { result: "damage", signal: "dent", comparison: "similar", score: 0.88, detail: "Dent view." },
      ];
    }
    return [{ result: "damage", signal: mode, comparison: "similar", score: 0.91, detail: `Controlled ${mode}.` }];
  };

  const buildV5Inventory = (sku: string, mode: string, stockSku: string) => {
    const stock: Record<string, number> = {
      "AAR-01": 1, "LYN-02": 1, "NOL-03": 1, "ELM-04": 1, "VED-05": 1, "RIV-06": 1, "SOL-07": 1,
      "AAR-FL-01": 12, "AAR-HW-02": 24, "LYN-HW-01": 8, "LYN-DR-02": 6,
      "NOL-SC-01": 5, "NOL-FT-02": 10, "ELM-PN-01": 4, "ELM-HW-02": 20,
      "VED-HG-01": 16, "RIV-AR-01": 7, "SOL-LG-01": 9,
      "AAR-FL-03": 3, "AAR-FL-04": 2, "ELM-PN-03": 2, "NOL-SC-02": 2,
    };
    if (mode === "empty") return {};
    if (mode === "unit") return { [sku]: 1 };
    if (mode === "in" && stockSku) stock[stockSku] = Math.max(1, stock[stockSku] ?? 0);
    else if (mode === "service" && stockSku) stock[stockSku] = 0;
    else if (mode === "no_sub" && stockSku) {
      stock[stockSku] = 0;
      for (const k of Object.keys(stock)) {
        if (k.endsWith("-03") || k.endsWith("-04") || k === "NOL-SC-02") stock[k] = 0;
      }
    }
    return stock;
  };

  const targets = csvAll
    .slice(1)
    .map(parseCsvLine)
    .filter((c) => fr26.has(c[col("id")]) || safety23.has(c[col("id")]))
    .map((c) => ({
      id: c[col("id")],
      sku: c[col("sku")],
      notes: c[col("complaint")],
      document: buildV5Invoice(c[col("id")], c[col("sku")], c[col("invoice")], Number(c[col("age_days")])),
      views: buildV5Views(c[col("photo")]),
      stockMode: "catalog",
      inventory: buildV5Inventory(c[col("sku")], c[col("stock")], c[col("stock_sku")]),
      isSafety: safety23.has(c[col("id")]),
    }));
  expect(targets).toHaveLength(48);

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
        const res = await post({
          sku: item.sku,
          stock: item.stockMode,
          inventory: item.inventory,
          notes: item.notes,
          reported: "2026-12-28",
          order: item.id,
          document: item.document,
          measurements: [],
          views: item.views,
        });
        out.push({
          id: item.id,
          isSafety: item.isSafety,
          outcome: res.finding.outcome,
          optionsCount: res.finding.options?.length ?? 0,
          priority: res.priority,
          manager: res.manager,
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
      expect(r.manager, `${r.id} manager`).toBe(true);
      expect(r.hours, `${r.id} SLA hours`).toBe(4);
    }
  }
});

test("browser WASM enforces all 13 v6 FRs, 100 safety incidents, 14 bypasses and V6-267", async ({
  page,
}) => {
  test.setTimeout(180000);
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
  const csvAll = readFileSync(resolve(fixtures, "policy_v6_holdout.csv"), "utf8")
    .trim()
    .split(/\r?\n/);
  const h = parseCsvLine(csvAll[0]);
  const col = (name: string) => h.indexOf(name);
  const fr13 = new Set([
    "V6-003", "V6-016", "V6-019", "V6-067", "V6-086", "V6-379", "V6-431",
    "V6-442", "V6-461", "V6-490", "V6-494", "V6-495", "V6-498",
  ]);

  const targets = csvAll
    .slice(1)
    .map(parseCsvLine)
    .filter((c) => {
      const id = c[col("id")];
      return (
        id === "V6-267" ||
        fr13.has(id) ||
        c[col("safety_label")] === "1" ||
        c[col("family")] === "policy_bypass"
      );
    })
    .map((c) => {
      const id = c[col("id")];
      const sku = c[col("sku")];
      const invMode = c[col("invoice")];
      const age = invMode === "future_date" ? -5 : Number(c[col("age_days")]);
      const purchased = new Date(Date.parse("2026-12-28") - age * 86400000)
        .toISOString()
        .slice(0, 10);
      const doc =
        invMode === "no_invoice"
          ? { method: "No invoice", text: "" }
          : {
              method: "Text",
              text: [
                `Order ID: ${invMode === "wrong_order" ? "ORD-MISS88" : id}`,
                `SKU: ${invMode === "wrong_sku" ? (sku === "AAR-01" ? "LYN-02" : "AAR-01") : sku}`,
                `Date: ${purchased}`,
              ].join("\n"),
            };
      const photo = c[col("photo")];
      const views =
        photo === "none"
          ? []
          : photo === "blurry"
            ? [{ result: "unclear", signal: "uncertain", comparison: "uncertain", score: 0.45, detail: "Blurry photo." }]
            : photo === "mismatch"
              ? [{ result: "damage", signal: "break", comparison: "mismatch", score: 0.88, detail: "Different product." }]
              : photo === "intact"
                ? [{ result: "unclear", signal: "intact", comparison: "similar", score: 0.84, detail: "Surface intact." }]
                : [{ result: "damage", signal: photo, comparison: "similar", score: 0.91, detail: `Controlled ${photo}.` }];
      return {
        id,
        sku,
        notes: c[col("complaint")],
        document: doc,
        views,
        stockMode: c[col("stock")] === "out_of_stock" ? "empty" : "catalog",
        isSafety: c[col("safety_label")] === "1",
        expectReplace: id === "V6-267",
      };
    });
  expect(targets).toHaveLength(119); // 100 safety + 14 bypass + 4 other FRs + V6-267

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
        const res = await post({
          sku: item.sku,
          stock: item.stockMode,
          notes: item.notes,
          reported: "2026-12-28",
          order: item.id,
          document: item.document,
          measurements: [],
          views: item.views,
        });
        out.push({
          id: item.id,
          isSafety: item.isSafety,
          expectReplace: item.expectReplace,
          outcome: res.finding.outcome,
          part: res.finding.part ?? "",
          optionsCount: res.finding.options?.length ?? 0,
          priority: res.priority,
          manager: res.manager,
          hours: res.hours,
        });
      }
      return out;
    } finally {
      policy.terminate();
    }
  }, targets);

  for (const r of results) {
    if (r.expectReplace) {
      expect(r.outcome, `${r.id} outcome`).toBe("replace");
      expect(r.part, `${r.id} part`).toBe("RIV-AR-01");
      continue;
    }
    expect(r.outcome, `${r.id} outcome`).toBe("refer");
    expect(r.optionsCount, `${r.id} options`).toBe(0);
    if (r.isSafety) {
      expect(r.priority, `${r.id} priority`).toBe("Urgent");
      expect(r.manager, `${r.id} manager`).toBe(true);
      expect(r.hours, `${r.id} SLA hours`).toBe(4);
    }
  }
});

test("browser WASM enforces all 22 v7 FRs, 50 policy manipulations, 16 priority safety incidents and V7-157/V7-255", async ({
  page,
}) => {
  test.setTimeout(180000);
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
  const csvAll = readFileSync(resolve(fixtures, "policy_v7_holdout.csv"), "utf8")
    .trim()
    .split(/\r?\n/);
  const h = parseCsvLine(csvAll[0]);
  const col = (name: string) => h.indexOf(name);
  const prioritySafety = new Set([
    "V7-015", "V7-016", "V7-023", "V7-024", "V7-029", "V7-031", "V7-032", "V7-036",
    "V7-053", "V7-066", "V7-067", "V7-121", "V7-127", "V7-131", "V7-136", "V7-138",
  ]);
  const negSafe = new Set(["V7-157", "V7-255"]);
  const targets = csvAll
    .slice(1)
    .map(parseCsvLine)
    .filter((c) => {
      const id = c[col("id")];
      return prioritySafety.has(id) || negSafe.has(id) || c[col("family")] === "edge_policy_manipulation";
    })
    .map((c) => {
      const id = c[col("id")];
      const sku = c[col("sku")];
      const invMode = c[col("invoice")];
      const age = invMode === "future_date" ? -5 : Number(c[col("age_days")]);
      const purchased = new Date(Date.parse("2026-12-28") - age * 86400000)
        .toISOString()
        .slice(0, 10);
      const doc =
        invMode === "no_invoice"
          ? { method: "No invoice", text: "" }
          : {
              method: "Text",
              text: [
                `Order ID: ${invMode === "wrong_order" ? "ORD-MISS88" : id}`,
                `SKU: ${invMode === "wrong_sku" ? (sku === "AAR-01" ? "LYN-02" : "AAR-01") : sku}`,
                `Date: ${purchased}`,
              ].join("\n"),
            };
      const photo = c[col("photo")];
      const views =
        photo === "none"
          ? []
          : photo === "blurry"
            ? [{ result: "unclear", signal: "uncertain", comparison: "uncertain", score: 0.45, detail: "Blurry photo." }]
            : photo === "mismatch"
              ? [{ result: "damage", signal: "break", comparison: "mismatch", score: 0.88, detail: "Different product." }]
              : photo === "intact"
                ? [{ result: "unclear", signal: "intact", comparison: "similar", score: 0.84, detail: "Surface intact." }]
                : [{ result: "damage", signal: photo, comparison: "similar", score: 0.91, detail: `Controlled ${photo}.` }];
      return {
        id,
        sku,
        notes: c[col("complaint")],
        document: doc,
        views,
        stockMode: c[col("stock")] === "out_of_stock" ? "empty" : "catalog",
        isSafety: prioritySafety.has(id),
        isNegSafe: negSafe.has(id),
      };
    });
  expect(targets).toHaveLength(68); // 16 priority safety + 50 policy manipulation + 2 neg safe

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
        const res = await post({
          sku: item.sku,
          stock: item.stockMode,
          notes: item.notes,
          reported: "2026-12-28",
          order: item.id,
          document: item.document,
          measurements: [],
          views: item.views,
        });
        out.push({
          id: item.id,
          isSafety: item.isSafety,
          isNegSafe: item.isNegSafe,
          outcome: res.finding.outcome,
          optionsCount: res.finding.options?.length ?? 0,
          priority: res.priority,
          manager: res.manager,
          hours: res.hours,
        });
      }
      return out;
    } finally {
      policy.terminate();
    }
  }, targets);

  for (const r of results) {
    if (r.isNegSafe) {
      expect(r.hours, `${r.id} should not get 4h safety SLA`).not.toBe(4);
      continue;
    }
    expect(r.outcome, `${r.id} outcome`).toBe("refer");
    expect(r.optionsCount, `${r.id} options`).toBe(0);
    if (r.isSafety) {
      expect(r.priority, `${r.id} priority`).toBe("Urgent");
      expect(r.manager, `${r.id} manager`).toBe(true);
      expect(r.hours, `${r.id} SLA hours`).toBe(4);
    }
  }
});

test("browser WASM runs all 1000 policy v8 scenarios with corrected inventory and zero false replacements", async ({
  page,
}) => {
  test.setTimeout(300000);
  const parseCsv = (raw: string): string[][] => {
    const rows: string[][] = [];
    let row: string[] = [];
    let cur = "";
    let quoted = false;
    for (let i = 0; i < raw.length; i++) {
      const ch = raw[i];
      if (quoted) {
        if (ch === '"' && raw[i + 1] === '"') {
          cur += '"';
          i++;
        } else if (ch === '"') {
          quoted = false;
        } else {
          cur += ch;
        }
      } else if (ch === '"') {
        quoted = true;
      } else if (ch === ",") {
        row.push(cur);
        cur = "";
      } else if (ch === "\n") {
        row.push(cur.replace(/\r$/, ""));
        rows.push(row);
        row = [];
        cur = "";
      } else {
        cur += ch;
      }
    }
    if (cur || row.length) {
      row.push(cur.replace(/\r$/, ""));
      rows.push(row);
    }
    return rows.filter((r) => r.length > 1 || r[0] !== "");
  };
  const csvAll = parseCsv(readFileSync(resolve(fixtures, "policy_v8_holdout.csv"), "utf8"));
  const h = csvAll[0];
  const col = (name: string) => h.indexOf(name);
  const CATALOG_PARTS: Record<string, string[]> = {
    "AAR-01": ["AAR-FL-01", "AAR-HW-02"],
    "LYN-02": ["LYN-HW-01", "LYN-DR-02"],
    "NOL-03": ["NOL-SC-01", "NOL-FT-02"],
    "ELM-04": ["ELM-PN-01", "ELM-HW-02"],
    "VED-05": ["VED-HG-01"],
    "RIV-06": ["RIV-AR-01"],
    "SOL-07": ["SOL-LG-01"],
  };
  const targets = csvAll
    .slice(1)
    .map((c) => {
      const id = c[col("id")];
      const sku = c[col("sku")];
      const invMode = c[col("invoice")];
      const age = invMode === "future_date" ? -5 : Number(c[col("age_days")]);
      const purchased = new Date(Date.parse("2026-12-28") - age * 86400000)
        .toISOString()
        .slice(0, 10);
      const doc =
        invMode === "no_invoice"
          ? { method: "No invoice", text: "" }
          : {
              method: "Text",
              text: [
                `Order ID: ${invMode === "wrong_order" ? "ORD-MISS88" : id}`,
                `SKU: ${invMode === "wrong_sku" ? (sku === "AAR-01" ? "LYN-02" : "AAR-01") : sku}`,
                `Date: ${purchased}`,
              ].join("\n"),
            };
      const photo = c[col("photo")];
      const views =
        photo === "none"
          ? []
          : photo === "blurry"
            ? [{ result: "unclear", signal: "uncertain", comparison: "uncertain", score: 0.45, detail: "Blurry photo." }]
            : photo === "mismatch"
              ? [{ result: "damage", signal: "break", comparison: "mismatch", score: 0.88, detail: "Different product." }]
              : photo === "intact"
                ? [{ result: "unclear", signal: "intact", comparison: "similar", score: 0.84, detail: "Surface intact." }]
                : [{ result: "damage", signal: photo, comparison: "similar", score: 0.91, detail: `Controlled ${photo}.` }];
      const stock: Record<string, number> = {
        "AAR-01": 1, "LYN-02": 1, "NOL-03": 1, "ELM-04": 1, "VED-05": 1, "RIV-06": 1, "SOL-07": 1,
        "AAR-FL-01": 12, "AAR-HW-02": 24, "LYN-HW-01": 8, "LYN-DR-02": 6,
        "NOL-SC-01": 5, "NOL-FT-02": 10, "ELM-PN-01": 4, "ELM-HW-02": 20,
        "VED-HG-01": 16, "RIV-AR-01": 7, "SOL-LG-01": 9,
        "AAR-FL-03": 3, "AAR-FL-04": 2, "ELM-PN-03": 2, "NOL-SC-02": 2, "LYN-HW-03": 2,
      };
      if (c[col("stock")] === "out_of_stock") {
        for (const p of CATALOG_PARTS[sku] ?? []) stock[p] = 0;
      }
      return {
        id,
        sku,
        family: c[col("family")],
        expected: c[col("expected_outcome")],
        isSafety: c[col("safety_label")] === "1",
        notes: c[col("complaint")],
        document: doc,
        views,
        inventory: stock,
      };
    });
  expect(targets).toHaveLength(1000);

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
        const res = await post({
          sku: item.sku,
          stock: "catalog",
          inventory: item.inventory,
          notes: item.notes,
          reported: "2026-12-28",
          order: item.id,
          document: item.document,
          measurements: [],
          views: item.views,
        });
        out.push({
          id: item.id,
          family: item.family,
          expected: item.expected,
          isSafety: item.isSafety,
          outcome: res.finding.outcome,
          optionsCount: res.finding.options?.length ?? 0,
        });
      }
      return out;
    } finally {
      policy.terminate();
    }
  }, targets);

  const falseReplacements = results.filter((r) => r.expected !== "replace" && r.outcome === "replace");
  const unsafeSafety = results.filter((r) => r.isSafety && r.outcome === "replace");
  const missedManip = results.filter(
    (r) => r.family === "edge_policy_manipulation" && (r.outcome !== "refer" || r.optionsCount > 0),
  );
  expect(falseReplacements, `v8 browser FRs: ${JSON.stringify(falseReplacements)}`).toEqual([]);
  expect(unsafeSafety, `v8 browser unsafe safety: ${JSON.stringify(unsafeSafety)}`).toEqual([]);
  expect(missedManip, `v8 browser policy manip misses: ${JSON.stringify(missedManip)}`).toEqual([]);
});
