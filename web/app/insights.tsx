import { useState } from "react";
import {
  AlarmClock,
  ArrowUpRight,
  CheckCircle2,
  Clock3,
  PackageCheck,
  TrendingDown,
} from "lucide-react";
import {
  caseNumber,
  money,
  productFor,
  type Case,
  type Workspace,
} from "./data";
import { byPriority, deadline, elapsed, ist } from "./service";
import { Badge } from "./shared";
import { Impact } from "./impact";
import { ServiceTrends } from "./service-trends";

const filters = [
  "Open cases",
  "Overdue",
  "Follow-ups",
  "New replies",
  "Manager attention",
  "Approvals",
  "Sourcing",
  "Resolved",
  "All cases",
] as const;
type Filter = (typeof filters)[number];

function dayLabel(day: string) {
  return new Date(day).toLocaleDateString("en-GB", {
    day: "numeric",
    month: "short",
    timeZone: "UTC",
  });
}

export function Insights({
  data,
  open,
}: {
  data: Workspace;
  open: (item: Case) => void;
}) {
  const [include, setInclude] = useState(true);
  const [range, setRange] = useState(7);
  const [filter, setFilter] = useState<Filter>("Open cases");
  const [day, setDay] = useState("");
  const [component, setComponent] = useState("");
  const [products, setProducts] = useState(false);
  const service = data.operations.cases;
  const now = Date.parse(data.operations.as_of);
  const cases = data.cases.filter(
    (c) => (include || !c.sample) && service[c.id],
  );
  const active = cases.filter((c) => service[c.id].priority !== "Done");
  const late = active.filter((c) => service[c.id].overdue);
  const done = cases.filter((c) => service[c.id].completed);
  const total = done.reduce((n, c) => n + (service[c.id].duration ?? 0), 0);
  const onTime = done.filter((c) => service[c.id].on_time).length;
  const approved = cases.filter((c) => c.status === "Approved");
  const saved = approved.reduce((sum, c) => sum + service[c.id].savings, 0);

  const days = Array.from({ length: range }, (_, i) => {
    const key = new Date(
      Date.parse(data.operations.today) - (range - i - 1) * 86400000,
    )
      .toISOString()
      .slice(0, 10);
    return {
      key,
      opened: cases.filter((c) => service[c.id].opened_day === key).length,
      resolved: cases.filter((c) => service[c.id].resolved_day === key).length,
    };
  });
  const peak = Math.max(1, ...days.flatMap((d) => [d.opened, d.resolved]));
  const breakdown = new Map<string, { name: string; count: number }>();
  for (const item of cases) {
    const product = productFor(data, item);
    if (!products && item.finding.issue !== "Damage") continue;
    const part = products
      ? product
      : product.parts.find((p) => p.sku === item.finding.part);
    if (!part) continue;
    breakdown.set(part.sku, {
      name: part.name,
      count: (breakdown.get(part.sku)?.count ?? 0) + 1,
    });
  }
  const frequent = [...breakdown]
    .sort(([, a], [, b]) => b.count - a.count)
    .slice(0, products ? undefined : 5);

  function select(next: Filter) {
    setComponent("");
    setDay("");
    setFilter(next);
  }
  const groups: Record<Filter, Case[]> = {
    "Open cases": active,
    Overdue: late,
    "Follow-ups": active.filter((c) => service[c.id].customer_due),
    "New replies": active.filter((c) => c.contact?.pending),
    "Manager attention": active.filter((c) => service[c.id].manager),
    Approvals: active.filter((c) => c.status === "Manager review"),
    Sourcing: active.filter((c) => c.status === "Sourcing"),
    Resolved: done,
    "All cases": cases,
  };
  const shown = groups[filter]
    .filter(
      (c) =>
        (!component ||
          (products
            ? c.product === component
            : c.finding.part === component && c.finding.issue === "Damage")) &&
        (!day ||
          service[c.id].opened_day === day ||
          service[c.id].resolved_day === day),
    )
    .sort(
      filter === "Follow-ups"
        ? (a, b) =>
            Date.parse(service[a.id].customer_due!) -
            Date.parse(service[b.id].customer_due!)
        : byPriority(service),
    );

  return (
    <main className="resource insights">
      <div className="line">
        <div>
          <h1>Operations overview</h1>
          <small>Insights · Updated {ist(data.operations.as_of)}</small>
        </div>
        <label className="toggle">
          <input
            type="checkbox"
            checked={include}
            onChange={(e) => {
              setInclude(e.target.checked);
              select("Open cases");
            }}
          />{" "}
          Include sample cases
        </label>
      </div>
      <div className="kpis">
        <section className="panel">
          <h3>
            <PackageCheck />
            Open cases
          </h3>
          <strong>{active.length}</strong>
          <small>
            {groups.Approvals.length} awaiting approval ·{" "}
            {groups.Sourcing.length} sourcing
          </small>
        </section>
        <section className="panel">
          <h3>
            <AlarmClock />
            Overdue
          </h3>
          <strong className={late.length ? "warn" : ""}>{late.length}</strong>
          <small>
            {active.filter((c) => service[c.id].priority === "High").length}{" "}
            high priority · {groups["Manager attention"].length} need a manager
          </small>
        </section>
        <section className="panel">
          <h3>
            <Clock3 />
            Avg. decision time
          </h3>
          <strong>{done.length ? elapsed(total / done.length) : "—"}</strong>
          <small>
            {done.length
              ? `${Math.round((100 * onTime) / done.length)}% on time · ${done.length} resolved`
              : "No decisions yet"}
          </small>
        </section>
        <section className="panel">
          <h3>
            <TrendingDown />
            Estimated savings
          </h3>
          <strong className="success">{money(saved)}</strong>
          <small>
            {approved.length} approved · {cases.length} total cases
          </small>
        </section>
      </div>
      <Impact cases={cases} data={data} />
      <ServiceTrends cases={cases} data={data} range={range} />
      <div className="insight-charts">
        <section className="panel activity">
          <div className="line">
            <h2>Warranty activity</h2>
            <select
              aria-label="Activity period"
              value={range}
              onChange={(e) => {
                setRange(Number(e.target.value));
                select("Open cases");
              }}
            >
              {[7, 14, 30].map((n) => (
                <option value={n} key={n}>
                  Last {n} days
                </option>
              ))}
            </select>
          </div>
          <div className="chart-key">
            <span>Opened</span>
            <span>Resolved</span>
            <small>IST</small>
          </div>
          <div className="activity-plot">
            <div className="axis">
              <span>{peak}</span>
              <span>{peak % 2 === 0 ? peak / 2 : ""}</span>
              <span>0</span>
            </div>
            {days.map((d, i) => {
              const label = dayLabel(d.key);
              const caption = `${label} · ${d.opened} opened · ${d.resolved} resolved`;
              return (
                <button
                  aria-label={caption}
                  title={caption}
                  key={d.key}
                  aria-pressed={day === d.key}
                  onClick={() => {
                    select("All cases");
                    setDay(day === d.key ? "" : d.key);
                  }}
                >
                  <span style={{ height: (d.opened * 100) / peak + "%" }} />
                  <span style={{ height: (d.resolved * 100) / peak + "%" }} />
                  <small>
                    {range <= 7 || i % Math.ceil(range / 5) === 0 ? label : ""}
                  </small>
                </button>
              );
            })}
          </div>
          <small>
            {day
              ? days
                  .filter((d) => d.key === day)
                  .map(
                    (d) =>
                      `${dayLabel(d.key)} · ${d.opened} opened · ${d.resolved} resolved`,
                  )
              : "Select a day to see the cases below."}
          </small>
        </section>
        <section className="panel frequent">
          <div className="line">
            <h2>{products ? "Cases by product" : "Reported damage"}</h2>
            <button
              className="link"
              onClick={() => {
                setProducts(!products);
                select("Open cases");
              }}
            >
              {products ? "By part" : "By product"}
            </button>
          </div>
          <small>
            {products ? "All claim types" : "Most frequently identified parts"}{" "}
            · All time
          </small>
          {frequent.length === 0 && (
            <p>
              {products
                ? "No products to show."
                : "No damaged parts identified."}
            </p>
          )}
          {frequent.map(([sku, d]) => (
            <button
              key={sku}
              aria-pressed={component === sku}
              onClick={() => {
                select("All cases");
                setComponent(component === sku ? "" : sku);
              }}
            >
              <div className="line">
                <span>
                  {d.name} <small>{sku}</small>
                </span>
                <strong>{d.count}</strong>
              </div>
              <progress max={frequent[0][1].count} value={d.count} />
            </button>
          ))}
        </section>
      </div>
      <section className="panel case-queue">
        <div className="line">
          <h2>
            Case queue <span className="count">{shown.length}</span>
          </h2>
          {(day || component) && (
            <button className="link" onClick={() => select("Open cases")}>
              Clear {day ? dayLabel(day) : component} ×
            </button>
          )}
        </div>
        <div className="queue-tabs">
          {filters.map((key) => (
            <button
              key={key}
              aria-pressed={key === filter}
              onClick={() => select(key)}
            >
              {key} <span>{groups[key].length}</span>
            </button>
          ))}
        </div>
        {shown.map((c) => {
          const entry = service[c.id];
          return (
            <button className="queue-row" key={c.id} onClick={() => open(c)}>
              <span>
                <strong>{c.finding.title}</strong>
                <small>
                  {caseNumber(c.id)} · {c.customer}
                </small>
              </span>
              <Badge status={c.status} />
              <span>
                {c.status === "Sourcing" && c.supply && (
                  <strong>
                    {c.supply.supplier} · {c.supply.state}
                  </strong>
                )}
                {filter === "Follow-ups" && entry.customer_due
                  ? "Contact customer by " + ist(entry.customer_due)
                  : entry.next || (entry.completed && ist(entry.completed))}
              </span>
              <span className="priority-label" data-level={entry.priority}>
                {entry.priority === "Done" && <CheckCircle2 />}
                {filter === "Follow-ups"
                  ? entry.contact_due
                    ? "Follow-up due"
                    : "Scheduled"
                  : deadline(entry, now)}
              </span>
              <ArrowUpRight />
            </button>
          );
        })}
        {!shown.length && <p>No matching cases.</p>}
      </section>
      <details className="panel calculation">
        <summary>How these numbers are calculated</summary>
        <p>
          Counts and averages cover all selected cases. Only the activity chart
          uses the chosen date range. A decision is the first approval or
          closure. Later edits do not change decision times.
        </p>
        <p>
          Decision targets run from the original report for 4 hours for safety
          concerns, 24 for damage and 48 for other claims. Overdue includes
          missed follow-ups. On-time performance measures the original decision
          target.
        </p>
        <p>
          Estimated savings compare the whole product with the replacement
          actually approved. Exchanges save ₹0. Amounts are fictional catalog
          estimates.
        </p>
      </details>
    </main>
  );
}
