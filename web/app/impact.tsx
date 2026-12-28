import { useSyncExternalStore } from "react";
import { ChartNoAxesColumn, Timer } from "lucide-react";
import { money, type Case, type Workspace } from "./data";

const key = "resolveiq-review-v1";
export type Trial = {
  scenario: string;
  manual: number;
  engine: number;
  matched: boolean;
};

function saved() {
  try {
    return sessionStorage.getItem(key) ?? "";
  } catch {
    return "";
  }
}

function trials(value: string): Trial[] {
  try {
    const rows = JSON.parse(value);
    if (!Array.isArray(rows)) return [];
    return rows
      .filter(
        (r) =>
          r &&
          typeof r.scenario === "string" &&
          Number.isFinite(r.manual) &&
          r.manual > 0 &&
          Number.isFinite(r.engine) &&
          r.engine >= 0 &&
          typeof r.matched === "boolean",
      )
      .slice(-50);
  } catch {
    return [];
  }
}

export function recordTrial(row: Trial) {
  try {
    sessionStorage.setItem(
      key,
      JSON.stringify([...trials(saved()).slice(-49), row]),
    );
    window.dispatchEvent(new Event("review-timed"));
  } catch {
    /* Storage is optional for a private browsing session. */
  }
}

function subscribe(refresh: () => void) {
  window.addEventListener("review-timed", refresh);
  return () => window.removeEventListener("review-timed", refresh);
}

export function Timings({ preview = false }: { preview?: boolean }) {
  const rows = trials(useSyncExternalStore(subscribe, saved, () => ""));
  if (!rows.length)
    return preview ? (
      <small>No timed reviews yet. Results stay in this browser tab.</small>
    ) : (
      <a href="#demo">Time a manual review in the demo</a>
    );
  const avg = (field: "manual" | "engine") =>
    rows.reduce((n, r) => n + r[field], 0) / rows.length;
  return (
    <div className="trial-stats">
      <strong>
        <Timer /> {rows.length} timed {rows.length === 1 ? "review" : "reviews"}{" "}
        in this tab
      </strong>
      <p>
        Mean manual choice {(avg("manual") / 1000).toFixed(1)} s · Engine{" "}
        {avg("engine").toFixed(1)} ms · {rows.filter((r) => r.matched).length}/
        {rows.length} matched the route
      </p>
      <small>
        Last 50 trials. Engine time covers the first server run per example,
        excluding network and human approval. These measure different tasks.
      </small>
      <button
        onClick={() => {
          sessionStorage.removeItem(key);
          window.dispatchEvent(new Event("review-timed"));
        }}
      >
        Clear timings
      </button>
    </div>
  );
}

export function Impact({ cases, data }: { cases: Case[]; data: Workspace }) {
  let whole = 0,
    parts = 0,
    count = 0;
  for (const item of cases) {
    if (item.status !== "Approved" || item.fulfillment?.kind === "exchange")
      continue;
    const product = data.products.find((p) => p.sku === item.product);
    const cost =
      item.fulfillment?.cost ??
      product?.parts.find((p) => p.sku === item.finding.part)?.cost;
    if (cost == null || !product) continue;
    count++;
    parts += cost;
    whole += item.fulfillment
      ? cost + item.fulfillment.savings
      : product.replacement_cost;
  }
  const referrals = cases.filter((c) => c.finding.outcome === "refer").length;
  return (
    <section className="panel impact">
      <div className="line">
        <h2>
          <ChartNoAxesColumn /> Replacement impact
        </h2>
        <a href="#demo">Open demo →</a>
      </div>
      <div className="impact-grid">
        <div>
          <small>Potential whole returns avoided</small>
          <strong>{count}</strong>
          <p>One per approved part, excluding exchanges.</p>
        </div>
        <div>
          <small>Approved parts vs whole units</small>
          <strong>
            {money(parts)} / {money(whole)}
          </strong>
          <div className="cost-track">
            <span
              style={{
                width: whole
                  ? Math.min(100, (100 * parts) / whole) + "%"
                  : "0%",
              }}
            />
          </div>
          <p>
            {whole
              ? Math.round((100 * (whole - parts)) / whole) +
                "% lower estimated item cost"
              : "No priced approvals yet"}
          </p>
        </div>
        <div>
          <small>Specialist referral rate</small>
          <strong>
            {cases.length
              ? Math.round((100 * referrals) / cases.length) + "%"
              : "—"}
          </strong>
          <p>
            {referrals} of {cases.length} latest findings. Every approval still
            needs a person.
          </p>
        </div>
      </div>
      <Timings />
    </section>
  );
}
