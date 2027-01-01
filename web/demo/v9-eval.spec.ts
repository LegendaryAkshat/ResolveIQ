import { expect, test } from "@playwright/test";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import type { Decision } from "./app/decision";

type Case = {
  data: { order: string } & Record<string, unknown>;
  outcome: string;
  safety: boolean;
  manipulation: boolean;
  reference: [string, string, string, number, string, boolean, number];
};

for (const [suite, count, minReplacements, maxAlarms] of [
  ["v9", 1500, 520, 12],
  ["v10", 300, 120, 0],
] as const) {
  test(`${suite} policy decisions match the offline graph and keep safety holds`, async ({ page }) => {
    test.setTimeout(360000);
    const cases: Case[] = JSON.parse(readFileSync(resolve(__dirname, "policy-cases.json"), "utf8"))[suite];
    expect(cases).toHaveLength(count);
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
          const res = await post(item);
          const opt = res.finding.options?.[0];
          out.push([
            res.finding.outcome,
            res.finding.part ?? "",
            opt ? (opt.kind === "source" ? "source" : opt.sku ?? "") : "",
            res.finding.options?.length ?? 0,
            res.priority,
            res.manager,
            res.hours,
          ] as const);
        }
        return out;
      } finally {
        policy.terminate();
      }
    }, cases.map((row) => row.data));

    expect(results).toHaveLength(cases.length);
    let replacements = 0;
    let falseAlarms = 0;
    for (const [index, row] of cases.entries()) {
      const id = row.data.order;
      const actual = results[index];
      expect(actual, id).toEqual(row.reference);
      const [outcome, , , options, priority, manager, hours] = actual;
      if (suite === "v10") expect(outcome, id).toBe(row.outcome);
      if (row.outcome !== "replace") expect(outcome, id).not.toBe("replace");
      if (row.outcome === "refer") expect(outcome, id).toBe("refer");
      if (row.manipulation || row.safety) expect(options, id).toBe(0);
      if (row.safety) {
        expect([priority, manager, hours], id).toEqual(["Urgent", true, 4]);
      } else if (hours === 4 && priority === "Urgent" && manager) {
        falseAlarms++;
      }
      if (outcome === "replace") replacements++;
    }
    expect(falseAlarms).toBeLessThanOrEqual(maxAlarms);
    expect(replacements).toBeGreaterThanOrEqual(minReplacements);
  });
}
