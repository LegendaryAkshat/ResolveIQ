import { ChartNoAxesCombined } from "lucide-react";
import type { Case, Workspace } from "./data";
import { elapsed } from "./service";

function ranked(items: string[]) {
  const counts = new Map<string, number>();
  for (const name of items) counts.set(name, (counts.get(name) ?? 0) + 1);
  return [...counts].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]));
}

function Ranking({ title, items }: { title: string; items: string[] }) {
  const rows = ranked(items);
  return (
    <div>
      <h3>{title}</h3>
      {!rows.length && <p>No matching cases</p>}
      {rows.slice(0, 5).map(([name, count]) => (
        <p key={name}>
          <span>{name}</span>
          <b>{count}</b>
        </p>
      ))}
    </div>
  );
}

export function ServiceTrends({
  cases,
  data,
  range,
}: {
  cases: Case[];
  data: Workspace;
  range: number;
}) {
  const { cases: service, today, flags } = data.operations;
  const approvals = cases.filter((c) => c.status === "Approved");
  const durations = approvals.flatMap((c) => service[c.id].duration ?? []);
  const parts = approvals
    .filter((c) => c.fulfillment?.kind !== "exchange")
    .flatMap((c) => c.fulfillment?.sku ?? c.finding.part ?? []);
  const suppliers = cases.flatMap((c) => (c.supply ? [c.supply] : []));
  const referrals = cases.filter((c) => c.finding.outcome === "refer");
  const flagged = cases.filter((c) => flags?.[c.id]?.length);
  function rate(offset: number) {
    const completed = cases.filter((c) => {
      const day = service[c.id].resolved_day;
      if (!day) return false;
      const age = (Date.parse(today) - Date.parse(day)) / 86400000;
      return age >= offset && age < offset + range;
    });
    const onTime = completed.filter((c) => service[c.id].on_time).length;
    return completed.length
      ? Math.round((100 * onTime) / completed.length) +
          "% (" +
          onTime +
          "/" +
          completed.length +
          ")"
      : "No decisions";
  }
  return (
    <details className="panel service-trends">
      <summary>
        <ChartNoAxesCombined /> Service performance{" "}
        <small>{flagged.length} cases with review flags</small>
      </summary>
      <div className="trend-grid">
        <div>
          <h3>Decisions within SLA</h3>
          <p>
            Last {range} days <b>{rate(0)}</b>
          </p>
          <p>
            Prior {range} days <b>{rate(range)}</b>
          </p>
          <h3>Average time to approval</h3>
          <p>
            {durations.length
              ? elapsed(
                  durations.reduce((a, b) => a + b, 0) / durations.length,
                ) + " from opening"
              : "No timed approvals"}
          </p>
        </div>
        <Ranking title="Parts reserved" items={parts} />
        <Ranking
          title="Referral reasons"
          items={referrals.flatMap((c) => c.finding.reasons)}
        />
        <div>
          <h3>Supplier requests</h3>
          {!suppliers.length && <p>No supplier activity</p>}
          {ranked(suppliers.map((s) => s.supplier)).map(([name, total]) => {
            const rows = suppliers.filter((s) => s.supplier === name);
            return (
              <article key={name}>
                <strong>{name}</strong>
                <p>
                  {rows.filter((s) => s.state === "Received").length} of {total}{" "}
                  received · {rows.filter((s) => s.state === "Delayed").length}{" "}
                  delayed
                </p>
              </article>
            );
          })}
        </div>
      </div>
      <small>
        SLA uses completed decisions in IST. Other metrics use all included
        cases. One referral can have multiple reasons.
      </small>
    </details>
  );
}
