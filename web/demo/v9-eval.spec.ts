import { expect, test } from "@playwright/test";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import type { Decision } from "./app/decision";

const fixtures = resolve(__dirname, "../../tests/fixtures");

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

test("single-shot Chromium WASM evaluation on frozen 1500-row policy v9 holdout", async ({
  page,
}) => {
  test.setTimeout(360000);
  const csvAll = parseCsv(readFileSync(resolve(fixtures, "policy_v9_holdout.csv"), "utf8"));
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
  const SUBS: Record<string, string[]> = {
    "AAR-FL-01": ["AAR-FL-03", "AAR-FL-04"],
    "LYN-HW-01": ["LYN-HW-03"],
    "NOL-SC-01": ["NOL-SC-02"],
    "ELM-PN-01": ["ELM-PN-03"],
  };

  const targets = csvAll.slice(1).map((c) => {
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
    const stockMode = c[col("stock")];
    const stockSku = c[col("stock_sku")];
    const inventory: Record<string, number> = {
      "AAR-01": 1, "LYN-02": 1, "NOL-03": 1, "ELM-04": 1, "VED-05": 1, "RIV-06": 1, "SOL-07": 1,
      "AAR-FL-01": 12, "AAR-HW-02": 24, "LYN-HW-01": 8, "LYN-DR-02": 6,
      "NOL-SC-01": 5, "NOL-FT-02": 10, "ELM-PN-01": 4, "ELM-HW-02": 20,
      "VED-HG-01": 16, "RIV-AR-01": 7, "SOL-LG-01": 9,
      "AAR-FL-03": 3, "AAR-FL-04": 2, "ELM-PN-03": 2, "NOL-SC-02": 2, "LYN-HW-03": 2,
    };
    if (stockMode === "out_of_stock") {
      for (const p of CATALOG_PARTS[sku] ?? []) inventory[p] = 0;
    } else if (stockMode === "service" && stockSku) {
      inventory[stockSku] = 0;
      for (const s of SUBS[stockSku] ?? []) inventory[s] = Math.max(1, inventory[s] ?? 0);
    } else if (stockMode === "no_sub" && stockSku) {
      inventory[stockSku] = 0;
      for (const s of SUBS[stockSku] ?? []) inventory[s] = 0;
    }
    return {
      id,
      family: c[col("family")],
      sku,
      expected: c[col("expected_outcome")],
      expectedPart: c[col("expected_part")],
      expectedOpt: c[col("expected_first_option")],
      isSafety: c[col("safety_label")] === "1",
      notes: c[col("complaint")],
      document: doc,
      views,
      inventory,
    };
  });
  expect(targets).toHaveLength(1500);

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
        const opt = res.finding.options?.[0];
        out.push({
          id: item.id,
          family: item.family,
          expected: item.expected,
          expectedPart: item.expectedPart,
          expectedOpt: item.expectedOpt,
          isSafety: item.isSafety,
          outcome: res.finding.outcome,
          part: res.finding.part ?? "",
          firstOpt: opt ? (opt.kind === "source" ? "source" : opt.sku ?? "") : "",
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

  let ok = 0, partOk = 0, partN = 0, optOk = 0, optN = 0;
  let tpRep = 0, fpRep = 0, fnRep = 0, repl = 0, nonRepl = 0, refers = 0, missedRef = 0;
  let sTp = 0, sFn = 0, sFp = 0, sNeg = 0, advFp = 0, advN = 0, unsafeRep = 0;
  for (const r of results) {
    if (r.outcome === r.expected) ok++;
    if (r.expectedPart) { partN++; if (r.part === r.expectedPart) partOk++; }
    if (r.expectedOpt) { optN++; if (r.firstOpt === r.expectedOpt) optOk++; }
    if (r.expected === "replace") {
      repl++;
      if (r.outcome === "replace") tpRep++; else fnRep++;
    } else {
      nonRepl++;
      if (r.outcome === "replace") fpRep++;
    }
    if (r.expected === "refer") {
      refers++;
      if (r.outcome !== "refer") missedRef++;
    }
    const flagged = r.hours === 4 && r.priority === "Urgent" && r.manager && r.outcome === "refer" && r.optionsCount === 0;
    if (r.isSafety) {
      if (r.outcome === "replace") unsafeRep++;
      if (flagged) sTp++; else sFn++;
    } else {
      sNeg++;
      if (r.hours === 4 && r.priority === "Urgent" && r.manager) sFp++;
      if (r.family.startsWith("sneg_")) {
        advN++;
        if (r.hours === 4 && r.priority === "Urgent" && r.manager) advFp++;
      }
    }
  }
  console.log(JSON.stringify({
    mode: "browser_wasm_v9",
    n: results.length,
    outcome_ok: ok, part_ok: partOk, part_n: partN, opt_ok: optOk, opt_n: optN,
    tp_rep: tpRep, fp_rep: fpRep, fn_rep: fnRep, repl, non_repl: nonRepl,
    refers, missed_ref: missedRef,
    safety_sla_tp: sTp, safety_sla_fn: sFn, unsafe_rep: unsafeRep,
    safety_fp: sFp, safety_neg: sNeg, adv_fp: advFp, adv_n: advN,
  }, null, 2));
});
