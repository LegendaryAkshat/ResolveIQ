import { useState } from "react";
import Image from "next/image";
import {
  CircleCheck,
  CircleX,
  Download,
  FileText,
  FlaskConical,
  LoaderCircle,
  MessageSquareText,
  Play,
  RotateCcw,
  ScanSearch,
} from "lucide-react";
import { money, productImage, type Invoice, type Workspace } from "./data";
import { MerchantComparison, PhotoComparison } from "./photo-comparison";
import { Investigation } from "./evidence";
import { OptionCard } from "./plan";
import {
  InvoiceComparison,
  InvoiceItems,
  InvoicePreview,
} from "./invoice-items";
import { Attachment } from "./new-case";
import { Dialog } from "./shared";
import {
  matches,
  photoExamples,
  runTest,
  scenarios,
  type Scenario,
  type TestInput,
  type TestResult,
} from "./lab-scenarios";

const outcome = {
  replace: "Recommend replacement",
  request: "Request evidence",
  refer: "Specialist review",
};

type Results = Record<string, TestResult>;

function downloadReport(results: Results) {
  // Only the fixed examples belong in the report. Exclude custom text and uploads.
  const rows = scenarios.map((scenario) => {
    const result = results[scenario.name];
    return {
      example: scenario.name,
      input: scenario.input,
      expected: { outcome: scenario.expected, part: scenario.part },
      actual: result.finding,
      items: result.invoice.items,
      passed: matches(scenario, result),
    };
  });
  const blob = new Blob([JSON.stringify(rows, null, 2)], {
    type: "application/json",
  });
  const link = document.createElement("a");
  link.href = URL.createObjectURL(blob);
  link.download = "resolveiq-examples.json";
  link.click();
  URL.revokeObjectURL(link.href);
}

function InvoiceScanner({ size, close }: { size: number; close: () => void }) {
  const [bill, setBill] = useState<Invoice>();
  const matches = bill?.catalog_matches ?? [];
  const [file, setFile] = useState<File | null>(null);
  return (
    <Dialog title="Scan invoice" close={close}>
      <p className="helper">
        Check model codes and UPCs against {size.toLocaleString("en-IN")}{" "}
        products. The file stays local and no case is created.
      </p>
      <Attachment
        name="invoice"
        label="Choose invoice"
        onSelect={(upload) => {
          setBill(undefined);
          setFile(upload);
        }}
        accept=".pdf,.txt,image/png,image/jpeg,image/webp"
        description="PDF, TXT or image · Up to 4 MB"
      />
      {file && (
        <div aria-live="polite">
          <InvoicePreview file={file} onRead={setBill} />
        </div>
      )}
      {matches.length > 0 && <MerchantComparison matches={matches} />}
    </Dialog>
  );
}

export function TestLab({ data }: { data: Workspace }) {
  const [scanning, setScanning] = useState(false);
  const [selected, setSelected] = useState(scenarios[0]);
  const [input, setInput] = useState(selected.input);
  const [revision, setRevision] = useState(0);
  const [results, setResults] = useState<Results>({});
  const [custom, setCustom] = useState<TestResult>();
  const [running, setRunning] = useState("");
  const [error, setError] = useState("");
  const edited = input !== selected.input;
  const result = edited ? custom : results[selected.name];
  const completed = Object.keys(results).length;
  const passed = scenarios.filter(
    (s) => results[s.name] && matches(s, results[s.name]),
  ).length;

  function select(example: Scenario, values = example.input) {
    setSelected(example);
    setInput(values);
    setRevision((n) => n + 1);
    setCustom(undefined);
    setError("");
  }

  function change(update: Partial<TestInput>) {
    setInput((previous) => ({ ...previous, ...update }));
    setCustom(undefined);
    setError("");
  }

  async function run(all: boolean) {
    setError("");
    if (all) setResults({});
    else if (edited) {
      setCustom(undefined);
    } else
      setResults((previous) => {
        const next = { ...previous };
        delete next[selected.name];
        return next;
      });
    for (const example of all ? scenarios : [selected]) {
      setRunning(example.name);
      try {
        const isCustom = !all && edited;
        const response = await runTest(isCustom ? input : example.input);
        if (isCustom) setCustom(response);
        else
          setResults((previous) => ({ ...previous, [example.name]: response }));
      } catch (err) {
        setError(example.name + " — " + (err as Error).message);
        break;
      }
    }
    setRunning("");
  }

  return (
    <main className="lab">
      {scanning && (
        <InvoiceScanner
          size={data.catalog_size}
          close={() => setScanning(false)}
        />
      )}
      <div className="line lab-title">
        <div>
          <h1>Test lab</h1>
          <p>
            Try a claim with sample stock. Runs stay local and leave your inbox
            unchanged.
          </p>
        </div>
        <div className="tools">
          {data.catalog_size > 0 && (
            <button className="secondary" onClick={() => setScanning(true)}>
              <ScanSearch /> Scan invoice
            </button>
          )}
          {completed === scenarios.length && (
            <button
              className="secondary"
              onClick={() => downloadReport(results)}
            >
              <Download /> Export results
            </button>
          )}
          <button
            className="primary"
            disabled={!!running}
            onClick={() => run(true)}
          >
            <Play /> Run all {scenarios.length} examples
          </button>
        </div>
      </div>
      <div className="lab-grid">
        <section className="panel examples">
          <h3>
            <FlaskConical /> Examples
          </h3>
          <div className="lab-score" role="status">
            <span>
              {completed
                ? passed + " of " + completed + " passed"
                : "Choose a scenario"}
            </span>
            <progress
              value={completed}
              max={scenarios.length}
              aria-label="Examples tested"
            />
          </div>
          <div className="lab-options">
            {scenarios.map((example, index) => {
              const saved = results[example.name];
              return (
                <button
                  key={example.name}
                  disabled={!!running}
                  aria-pressed={example === selected && !edited}
                  onClick={() => select(example)}
                >
                  {running === example.name ? (
                    <LoaderCircle className="spin" />
                  ) : !saved ? (
                    <span>{String(index + 1).padStart(2, "0")}</span>
                  ) : matches(example, saved) ? (
                    <CircleCheck className="success" aria-label="Passed" />
                  ) : (
                    <CircleX className="warn" aria-label="Failed" />
                  )}
                  {example.name}
                </button>
              );
            })}
          </div>
          <div className="lab-photos presets">
            <strong>Photo examples</strong>
            <div className="pair">
              {photoExamples.map(({ label, image, claim }) => {
                const path = "/inspection/" + image + ".webp";
                return (
                  <button
                    key={image}
                    disabled={!!running}
                    aria-pressed={input.samplePhoto === path}
                    onClick={() => {
                      select(selected, { ...claim, samplePhoto: path });
                    }}
                  >
                    <Image src={path} width={72} height={56} alt="" />
                    {label}
                  </button>
                );
              })}
            </div>
          </div>
          <div className="lab-downloads">
            <strong>Sample files</strong>
            <a download href="/samples/chairs.pdf">
              <Download /> Two-item PDF
            </a>
            <a download href="/products/split.webp">
              <Download /> Damage photo
            </a>
          </div>
        </section>

        <form
          className="panel lab-input"
          onSubmit={(event) => {
            event.preventDefault();
            run(false);
          }}
        >
          <div className="line">
            <h3>
              <FileText /> {edited ? "Custom claim" : selected.name}
            </h3>
            <button
              className="link"
              type="button"
              disabled={!!running}
              onClick={() => select(selected)}
            >
              <RotateCcw /> Reset
            </button>
          </div>
          <fieldset key={revision} disabled={!!running}>
            <ClaimFields
              input={input}
              data={data}
              selected={selected}
              change={change}
            />
            {error && <p role="alert">{error}</p>}
            <button className="primary wide">
              {running ? <LoaderCircle className="spin" /> : <ScanSearch />} Run
              test
            </button>
          </fieldset>
        </form>

        <div className="stack lab-results" aria-live="polite">
          {result ? (
            <LabResult
              input={input}
              data={data}
              selected={selected}
              result={result}
            />
          ) : (
            <section className="panel lab-expected">
              <span className="lab-symbol">
                <ScanSearch />
              </span>
              <strong>
                {edited ? "Ready to investigate" : "Expected result"}
              </strong>
              <h2>
                {edited
                  ? "Custom claim"
                  : selected.name === "Out of stock"
                    ? "Compare replacements"
                    : outcome[selected.expected]}
              </h2>
              <p>
                {edited
                  ? "Run this test to check the invoice, policy and stock for your changes."
                  : selected.why}
              </p>
              <small>
                {edited
                  ? "Custom tests are excluded from the example report."
                  : "Run the test to compare the actual decision and part."}
              </small>
            </section>
          )}
        </div>
      </div>
    </main>
  );
}

function ClaimFields({
  input,
  change,
  data,
  selected,
}: {
  input: TestInput;
  change: (update: Partial<TestInput>) => void;
  data: Workspace;
  selected: Scenario;
}) {
  return (
    <>
      <label>
        Product
        <select
          value={input.product}
          onChange={(e) => change({ product: e.target.value })}
        >
          {data.products.map((p) => (
            <option key={p.sku} value={p.sku}>
              {p.name} · {p.sku}
            </option>
          ))}
        </select>
      </label>
      <label>
        Simulated stock
        <select
          value={input.stockMode ?? "catalog"}
          onChange={(e) => change({ stockMode: e.target.value })}
        >
          <option value="catalog">Sample warehouse</option>
          <option value="restocked">Original parts restocked</option>
          <option value="service">Original parts unavailable</option>
          <option value="unit">Whole products only</option>
          <option value="empty">No stock available</option>
        </select>
      </label>
      <div className="pair">
        <label>
          Order ID
          <input
            required
            value={input.order}
            pattern="[A-Za-z0-9][A-Za-z0-9\-]{2,31}"
            onChange={(e) => change({ order: e.target.value })}
          />
        </label>
        <label>
          Report date
          <input
            type="date"
            required
            value={input.reported}
            onChange={(e) => change({ reported: e.target.value })}
          />
        </label>
      </div>
      <label>
        Customer complaint
        <textarea
          value={input.complaint}
          rows={3}
          required
          minLength={8}
          maxLength={3000}
          onChange={(e) => change({ complaint: e.target.value })}
        />
      </label>
      {!input.invoice &&
        (input.samplePdf ? (
          <div className="line sample-file">
            <span>chairs.pdf attached</span>
            <button
              type="button"
              className="link"
              onClick={() => change({ samplePdf: false })}
            >
              Use text
            </button>
          </div>
        ) : (
          <label>
            Invoice text
            <textarea
              className="invoice-text"
              rows={3}
              placeholder="Leave empty to test a missing invoice."
              value={input.text}
              onChange={(e) => change({ text: e.target.value })}
            />
          </label>
        ))}
      <div className="pair">
        <Attachment
          name="invoice"
          label="Upload invoice"
          description={
            input.samplePdf ? "Replaces sample PDF" : "Overrides invoice text"
          }
          accept=".pdf,.txt,image/png,image/jpeg,image/webp"
          onSelect={(file) => change({ invoice: file ?? undefined })}
        />
        <Attachment
          name="photo"
          multiple
          label="Product photo"
          description="Up to 3 angles · 4 MB each"
          accept="image/png,image/jpeg,image/webp"
          onSelect={(file, files) =>
            change({
              photo: file ?? undefined,
              morePhotos: files.slice(1),
              samplePhoto: undefined,
            })
          }
        />
      </div>
      {selected.tryPhotos &&
        !input.photo &&
        !input.samplePhoto?.startsWith("/inspection/") && (
          <div className="lab-photos">
            <strong>Try a sample photo</strong>
            <div className="pair">
              {(["split", "chair"] as const).map((name) => (
                <button
                  type="button"
                  key={name}
                  aria-pressed={
                    "/products/" + name + ".webp" === input.samplePhoto
                  }
                  onClick={() =>
                    change({
                      samplePhoto:
                        "/products/" + name + ".webp" === input.samplePhoto
                          ? undefined
                          : "/products/" + name + ".webp",
                    })
                  }
                >
                  <Image
                    src={"/products/" + name + ".webp"}
                    width={42}
                    height={40}
                    alt=""
                  />
                  {name === "split" ? "Cracked leg" : "Whole chair"}
                </button>
              ))}
            </div>
          </div>
        )}
      <small>
        Use fictional data only. Files up to 4 MB each.{" "}
        {data.vision
          ? "Local photo analysis is on."
          : "Photos will need manual review."}
      </small>
    </>
  );
}

function LabResult({
  input,
  data,
  selected,
  result,
}: {
  input: TestInput;
  data: Workspace;
  selected: Scenario;
  result: TestResult;
}) {
  const edited = input !== selected.input;
  const upload = input.samplePhoto || input.photo;
  const product = data.products.find((p) => p.sku === input.product);
  const reference =
    result.photo.reference || (product && productImage(product));
  return (
    <>
      <section
        className="panel lab-decision"
        data-outcome={result.finding.outcome}
      >
        <div className="line">
          <strong>Test result</strong>
          {!edited &&
            (matches(selected, result) ? (
              <small className="success">Matches expectation</small>
            ) : (
              <small className="warn">
                Expected {outcome[selected.expected]} · {selected.part}
              </small>
            ))}
        </div>
        <h2>
          {result.finding.options?.length
            ? "Compare replacements"
            : outcome[result.finding.outcome]}
        </h2>
        {result.finding.reasons
          .filter((reason) => !upload || reason !== result.photo.detail)
          .map((reason) => (
            <p key={reason}>{reason}</p>
          ))}
        {result.finding.options?.map((option, index) => (
          <OptionCard
            key={option.sku}
            option={option}
            recommended={index === 0}
          />
        ))}
        {result.finding.outcome === "replace" && (
          <PartCost
            data={data}
            sku={input.product}
            code={result.finding.part}
          />
        )}
      </section>
      {result.photo.views?.map((view, i) => (
        <p key={i}>
          <strong>
            View {i + 1} · {view.comparison}
          </strong>{" "}
          {view.detail}
        </p>
      ))}
      {upload && (
        <PhotoComparison
          source={upload}
          photo={result.photo}
          sku={input.product}
          fallback={reference}
        />
      )}
      <section className="panel lab-invoice">
        <InvoiceComparison
          invoice={result.invoice}
          order={input.order}
          product={input.product}
          reported={input.reported}
        />
        <InvoiceItems invoice={result.invoice} />
      </section>
      <Investigation item={result} />
      <section className="panel reply">
        <h3>
          <MessageSquareText /> Customer reply
        </h3>
        <p>{result.finding.reply}</p>
      </section>
    </>
  );
}

function PartCost({
  data,
  sku,
  code,
}: {
  data: Workspace;
  sku: string;
  code: string | null;
}) {
  const product = data.products.find((p) => p.sku === sku);
  const part = product?.parts.find((p) => p.sku === code);
  if (!part || !product) return null;
  return (
    <p>
      {part.name} · {part.sku} · {money(part.cost)}
      <br />
      Estimated saving of{" "}
      <strong>{money(product.replacement_cost - part.cost)}</strong> over
      replacing the full product.
    </p>
  );
}
