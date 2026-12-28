"use client";

import Image from "next/image";
import { useEffect, useState } from "react";
import chair from "../public/products/chair.webp";
import split from "../public/products/split.webp";
import { Brand } from "./brand";
import {
  ArrowRight,
  ArrowLeft,
  ArrowUpRight,
  RotateCcw,
  ShieldCheck,
  Clock3,
  CheckCircle2,
  TriangleAlert,
  MessagesSquare,
  ScanSearch,
  ChevronRight,
} from "lucide-react";
import {
  api,
  money,
  type Case,
  type EvidenceReport,
  type Source,
} from "./data";
import { Citations } from "./citations";
import { recordTrial, Timings } from "./impact";
import { ReportLink, Timings as StageTimes } from "./review";

const examples = [
  ["repair", "Original claim"],
  ["conflict", "Different invoice"],
  ["shortage", "No stock"],
  ["no-photo", "Missing photo"],
] as const;
const routes = {
  replace: "Replace one part",
  refer: "Escalate the claim",
  manager: "Request a substitute",
  request: "Ask for evidence",
};
type Route = keyof typeof routes;
type Scenario = (typeof examples)[number][0];
type Sample = {
  order: string;
  customer: string;
  complaint: string;
  product: string;
  sku: string;
  reported: string;
  invoice: Case["invoice"];
  photo: Case["photo"];
  units: number;
  whole: number;
  part_cost: number;
  part: string;
  guide: string;
  policies: { ref: string; text: string }[];
  finding: Case["finding"] & { report: EvidenceReport };
  answers: { question: string; answer: string; sources: Source[] }[];
  drafts: { review: string; manager?: string; approved?: string };
  engine_ms: number;
};

export default function Walkthrough({
  samples,
  signedIn,
}: {
  samples?: Record<Scenario, Sample>;
  signedIn?: boolean;
}) {
  const [scenario, setScenario] = useState<Scenario>("repair");
  const [attempt, setAttempt] = useState(0);
  return (
    <main className="walk">
      <header>
        <Brand />
        {samples ? (
          <a
            className="secondary"
            href="https://github.com/LegendaryAkshat/ResolveIQ"
          >
            View on GitHub <ArrowUpRight />
          </a>
        ) : (
          <a className="secondary" href="#">
            <ArrowLeft /> {signedIn ? "Workspace" : "Sign in"}
          </a>
        )}
      </header>
      <div className="tour-intro">
        <div>
          <small>INTERACTIVE DEMO</small>
          <h1>Does the whole chair need to go back?</h1>
          <p>
            Change one detail in Asha’s claim and see how the recommendation
            changes.
          </p>
        </div>
        <span>
          <ShieldCheck /> Fictional case ·{" "}
          {samples ? "Recorded results" : "No live changes"}
        </span>
      </div>
      <nav aria-label="Demo scenarios">
        {examples.map(([id, name], i) => (
          <button
            key={id}
            aria-pressed={scenario === id}
            onClick={() => setScenario(id)}
          >
            <span>{i + 1}</span>
            {name}
          </button>
        ))}
      </nav>
      <Example
        key={scenario + attempt}
        scenario={scenario}
        recorded={samples?.[scenario]}
        reset={() => setAttempt((a) => a + 1)}
      />
    </main>
  );
}

function Example({
  scenario,
  recorded,
  reset,
}: {
  scenario: Scenario;
  recorded?: Sample;
  reset: () => void;
}) {
  const [sample, setSample] = useState<Sample | undefined>(recorded);
  const [failed, setFailed] = useState(false);
  const [start, setStart] = useState<number>();
  const [choice, setChoice] = useState<Route>();
  const [elapsed, setElapsed] = useState(0);
  const [show, setShow] = useState(false);
  useEffect(() => {
    if (recorded) return;
    const controller = new AbortController();
    api<Sample>("demo/" + scenario, { signal: controller.signal })
      .then(setSample)
      .catch(() => {
        if (!controller.signal.aborted) setFailed(true);
      });
    return () => controller.abort();
  }, [scenario, recorded]);
  if (failed)
    return (
      <div className="panel walk-error" role="alert">
        The example couldn’t load.{" "}
        <button className="secondary" onClick={reset}>
          Try again
        </button>
      </div>
    );
  if (!sample)
    return (
      <div className="panel walk-error" role="status">
        Checking the sample evidence… The first visit can take a moment.
      </div>
    );
  const s = sample;
  const sub = s.finding.options?.find((o) => o.kind === "substitute");
  const route: Route = sub ? "manager" : s.finding.outcome;
  function decide(value: Route, end: number) {
    if (start === undefined || show) return;
    const manual = Math.max(1, Math.round(end - start));
    setElapsed(manual);
    setChoice(value);
    setShow(true);
    recordTrial({
      scenario,
      manual,
      engine: s.engine_ms,
      matched: value === route,
    });
  }
  return (
    <>
      <div className="tour-grid">
        <section className="panel tour-claim">
          <div className="line">
            <h2>Customer claim</h2>
            <small>{s.order}</small>
          </div>
          <blockquote>“{s.complaint}”</blockquote>
          <p>
            {s.customer} · Reported {s.reported}
          </p>
          <div className="tour-photos">
            <figure>
              <Image
                src={chair}
                alt="Catalog dining chair"
                width={340}
                height={230}
              />
              <figcaption>Catalog · {s.sku}</figcaption>
            </figure>
            <figure>
              {scenario === "no-photo" ? (
                <span>No upload</span>
              ) : (
                <Image
                  src={split}
                  alt="Customer photo showing a split wooden leg"
                  width={340}
                  height={230}
                />
              )}
              <figcaption>Customer photo</figcaption>
            </figure>
          </div>
          <h3>{s.product}</h3>
          <dl>
            <dt>Invoice order</dt>
            <dd>{s.invoice.order}</dd>
            <dt>Invoice SKU</dt>
            <dd>{s.invoice.product}</dd>
            <dt>Purchased</dt>
            <dd>{s.invoice.purchased}</dd>
            <dt>Front leg · {s.part}</dt>
            <dd>{s.units} in stock</dd>
          </dl>
          <details open={start !== undefined && !show}>
            <summary>Assembly guide & warranty</summary>
            <p>{s.guide}</p>
            {s.policies.map((p) => (
              <p key={p.ref}>
                <strong>{p.ref}</strong> {p.text}
              </p>
            ))}
            {sub && (
              <p>
                {sub.name} · {sub.sku} available. {sub.reason}
              </p>
            )}
          </details>
        </section>
        <div className="tour-column">
          {!show ? (
            <section className="panel tour-decision">
              <div className="tour-icon">
                <ScanSearch />
              </div>
              {start === undefined ? (
                <>
                  <h2>How would you resolve this?</h2>
                  <p>
                    See how ResolveIQ checks the invoice, matches the part and
                    applies the warranty. Or time your own decision before
                    revealing the result.
                  </p>
                  <button className="primary" onClick={() => setShow(true)}>
                    Show investigation <ArrowRight />
                  </button>
                  <button
                    className="secondary"
                    onClick={(e) => setStart(e.timeStamp)}
                  >
                    <Clock3 /> Start timed review
                  </button>
                  <small>
                    Timing runs from Start to your choice. You can review the
                    evidence first.
                  </small>
                </>
              ) : (
                <>
                  <h2>Choose your next step</h2>
                  <p role="status">
                    Timer running. Use the guide and warranty, then choose one
                    route to stop the timer.
                  </p>
                  {(Object.keys(routes) as Route[]).map((key) => (
                    <button
                      key={key}
                      className="secondary"
                      onClick={(e) => decide(key, e.timeStamp)}
                    >
                      {routes[key]}
                      <ChevronRight />
                    </button>
                  ))}
                  <button onClick={reset}>Cancel timing</button>
                </>
              )}
            </section>
          ) : (
            <>
              {choice && (
                <div className="tour-result" role="status">
                  You chose “{routes[choice]}” in {(elapsed / 1000).toFixed(1)}{" "}
                  s.{" "}
                  {choice === route
                    ? "Same route as ResolveIQ."
                    : "See why the routes differ below."}
                </div>
              )}
              <Decision
                sample={s}
                reportHref={
                  recorded
                    ? "./" + scenario + ".pdf"
                    : "/api/demo/" + scenario + "/report"
                }
                route={route}
                reset={reset}
              />
            </>
          )}
          <section className="panel tour-timing">
            <Timings preview />
          </section>
        </div>
      </div>
    </>
  );
}

function Decision({
  sample: s,
  reportHref,
  route,
  reset,
}: {
  sample: Sample;
  reportHref: string;
  route: Route;
  reset: () => void;
}) {
  const [stage, setStage] = useState<keyof Sample["drafts"]>("review");
  const [question, setQuestion] = useState(0);
  const answer = s.answers[question];
  const report = s.finding.report;
  const sub = s.finding.options?.find((o) => o.kind === "substitute");
  const cost = sub?.cost ?? s.part_cost;
  const eligible = route === "replace" || route === "manager";
  return (
    <>
      <section className="panel tour-verdict" aria-live="polite">
        <div className="line">
          <small>RECOMMENDATION</small>
          <button onClick={reset}>
            <RotateCcw />
            Reset
          </button>
        </div>
        <h2>{routes[route]}</h2>
        <p>{s.finding.reasons.join(" ") || report.summary}</p>
        {sub && (
          <p>
            {sub.name} · {sub.sku}. {sub.reason} A manager must approve it. You
            can also source the original.
          </p>
        )}
        {eligible && (
          <div className="tour-cost">
            <div>
              <small>Whole chair</small>
              <strong>{money(s.whole)}</strong>
            </div>
            <div>
              <small>{sub ? "Substitute" : "Front leg"}</small>
              <strong>{money(cost)}</strong>
            </div>
            <div>
              <small>Potential saving</small>
              <strong>{money(s.whole - cost)}</strong>
            </div>
          </div>
        )}
        <small>
          {eligible ? "Illustrative item costs. " : "No reservation. "}First
          server run {s.engine_ms} ms · Replayed sample
        </small>
      </section>
      <section className="panel tour-proof">
        <div className="line case-report">
          <h3>Investigation trace</h3>
          <ReportLink href={reportHref} />
        </div>
        <p>
          {s.photo.signal
            ? "CLIP + defect classifier"
            : s.photo.result === "missing"
              ? "No customer photo"
              : "Labeled sample"}{" "}
          · {report.method}
        </p>
        {report.steps.map((step, i) => {
          const check = s.finding.checks[i];
          return (
            <details key={step.stage} open={!!check && !check.passed}>
              <summary>
                {(check?.passed ?? eligible) ? (
                  <CheckCircle2 />
                ) : (
                  <TriangleAlert />
                )}
                {step.stage}
                <small>{step.confidence} confidence</small>
              </summary>
              {check && <p>{check.detail}</p>}
              <p>{step.basis}</p>
              <Citations sources={report.sources} refs={step.refs} />
            </details>
          );
        })}
        <StageTimes report={report} />
      </section>
      <section className="panel tour-draft">
        <h3>
          <MessagesSquare />
          Customer update
        </h3>
        <small>Local template · Simulation only · Nothing sent</small>
        <p>{s.drafts[stage]}</p>
        {eligible && stage !== "approved" && (
          <button
            className="primary"
            onClick={() =>
              setStage(sub && stage === "review" ? "manager" : "approved")
            }
          >
            {sub && stage === "review"
              ? "Send to demo manager"
              : sub
                ? "Simulate manager approval"
                : "Simulate approval"}{" "}
            <ArrowRight />
          </button>
        )}
        {stage === "approved" && (
          <small>
            Simulated approval complete. Real stock and claims are unchanged.
          </small>
        )}
      </section>
      <section className="panel tour-ask">
        <h3>Ask about the investigation</h3>
        <div>
          {s.answers.map((item, i) => (
            <button
              aria-pressed={question === i}
              onClick={() => setQuestion(i)}
              key={item.question}
            >
              {item.question}
            </button>
          ))}
        </div>
        <p>{answer.answer}</p>
        <Citations sources={answer.sources} />
      </section>
    </>
  );
}
