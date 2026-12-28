"use client";

import { useEffect, useRef, useState, type ComponentProps } from "react";
import Image from "next/image";
import {
  ArrowRight,
  BookOpen,
  FileText,
  ImagePlus,
  LockKeyhole,
  ScanSearch,
  RotateCcw,
  ChevronRight,
  X,
} from "lucide-react";
import { Brand } from "../../app/brand";
import { money } from "../../app/data";
import Walkthrough from "../../app/walkthrough";
import chair from "../../public/products/chair.webp";
import split from "../../public/products/split.webp";
import {
  decide,
  parseInvoice,
  type Catalog,
  type Evidence,
  type Claim,
} from "./decision";
import { imageTypes, maxBytes, inspect, scanInvoice } from "./scan";

type Samples = ComponentProps<typeof Walkthrough>["samples"];
type Run = { claim: Claim; evidence: Evidence; seconds: number };
const signals: Record<string, string> = {
  break: "Crack or broken component",
  scratch: "Scratch or scuff",
  dent: "Dent or indentation",
  intact: "No clear damage",
  uncertain: "Inconclusive",
  unrelated: "Possibly unrelated",
  hardware: "Hardware visible",
  empty: "Possible empty packet",
};

export function DemoApp({
  samples,
  catalog,
}: {
  samples: Samples;
  catalog: Catalog;
}) {
  const [guided, setGuided] = useState(false);
  const [version, setVersion] = useState(0);
  if (guided)
    return <Walkthrough samples={samples} onLive={() => setGuided(false)} />;
  return (
    <Live
      key={version}
      catalog={catalog}
      reset={() => setVersion((v) => v + 1)}
      examples={() => setGuided(true)}
    />
  );
}

function Upload({
  photo,
  file,
  onChange,
}: {
  photo?: boolean;
  file?: File;
  onChange: (file?: File) => void;
}) {
  const label = photo ? "Product photo" : "Invoice";
  const accept = [
    ...imageTypes,
    ...(photo ? [] : ["application/pdf", "text/plain"]),
  ].join(",");
  return (
    <div className="attachment">
      <label>
        {photo ? <ImagePlus /> : <FileText />}
        <span>
          <strong>{label}</strong>
          <small>
            {file?.name || (photo ? "JPEG, PNG or WebP" : "PDF, image or TXT")}
          </small>
        </span>
        <input
          type="file"
          aria-label={label}
          accept={accept}
          onChange={(e) => {
            const file = e.target.files?.[0];
            e.target.value = "";
            if (file) onChange(file);
          }}
        />
      </label>
      {file && (
        <button
          type="button"
          aria-label={"Remove " + label}
          onClick={() => onChange()}
        >
          <X />
        </button>
      )}
    </div>
  );
}

function Live({
  catalog,
  reset,
  examples,
}: {
  catalog: Catalog;
  reset: () => void;
  examples: () => void;
}) {
  const [product, setProduct] = useState(catalog.products[0]);
  const [part, setPart] = useState(product.parts[0]);
  const [missing, setMissing] = useState(false);
  const [order, setOrder] = useState("");
  const [notes, setNotes] = useState("");
  const [photo, setPhoto] = useState<File>();
  const [invoice, setInvoice] = useState<File>();
  const [run, setRun] = useState<Run>();
  const [preview, setPreview] = useState("");
  useEffect(
    () => () => {
      if (preview) URL.revokeObjectURL(preview);
    },
    [preview],
  );
  const [status, setStatus] = useState("");
  const [error, setError] = useState("");
  const active = useRef<AbortController | null>(null);
  const output = useRef<HTMLElement>(null);
  useEffect(() => () => active.current?.abort(), []);
  useEffect(() => {
    if (run) {
      output.current?.focus({ preventScroll: true });
      if (window.innerWidth <= 800) output.current?.scrollIntoView();
    }
  }, [run]);

  function changed() {
    setRun(undefined);
    setPreview("");
    setError("");
  }
  function attach(file: File | undefined, isPhoto: boolean) {
    changed();
    const set = isPhoto ? setPhoto : setInvoice;
    set(undefined);
    if (!file) return;
    if (!file.size || file.size > maxBytes)
      return setError("Each file must be nonempty and at most 4 MB.");
    if (
      !imageTypes.includes(file.type) &&
      (isPhoto || !["application/pdf", "text/plain"].includes(file.type))
    )
      return setError(
        "Unsupported file. Choose an image for the photo or an image, PDF or TXT for the invoice.",
      );
    set(file);
  }
  async function sample() {
    changed();
    setStatus("Opening the sample files…");
    const controller = new AbortController();
    active.current = controller;
    try {
      const response = await fetch(split.src, { signal: controller.signal });
      if (!response.ok) throw new Error();
      const blob = await response.blob();
      const item = catalog.products[0];
      setProduct(item);
      setPart(item.parts[0]);
      setOrder("ORD-84167");
      setMissing(false);
      setNotes("The front left leg arrived with a deep crack.");
      setPhoto(new File([blob], "split-leg.webp", { type: "image/webp" }));
      const date = new Date(Date.now() - 7 * 86400000)
        .toISOString()
        .slice(0, 10);
      setInvoice(
        new File(
          ["Order ID: ORD-84167\nSKU: AAR-01\nDate: " + date],
          "chair-invoice.txt",
          { type: "text/plain" },
        ),
      );
    } catch {
      if (!controller.signal.aborted)
        setError("Couldn’t open the sample files. Please retry.");
    } finally {
      active.current = null;
      setStatus("");
    }
  }
  async function investigate() {
    if (active.current) return;
    changed();
    const start = performance.now();
    const controller = new AbortController();
    const { signal } = controller;
    active.current = controller;
    const progress = (text: string) => {
      if (!signal.aborted) setStatus(text);
    };
    const timeout = setTimeout(() => controller.abort("timeout"), 180000);
    const evidence: Evidence = {};
    const reported = new Date().toISOString().slice(0, 10);
    try {
      progress("Checking your files…");
      if (invoice) {
        const { text, method } = await scanInvoice(invoice, progress, signal);
        evidence.invoice = { ...parseInvoice(text), method };
      }
      signal.throwIfAborted();
      if (photo) {
        progress("Preparing the photo model…");
        evidence.photo = await inspect(photo, product.image, progress, signal);
      }
      signal.throwIfAborted();
      if (photo) setPreview(URL.createObjectURL(photo));
      setRun({
        claim: { order, notes, product, part, reported, missing },
        evidence,
        seconds: (performance.now() - start) / 1000,
      });
    } catch (e) {
      if (signal.reason === "timeout")
        setError(
          "The investigation timed out. Check your connection and retry.",
        );
      else if (!signal.aborted)
        setError(
          e instanceof Error
            ? e.message
            : "Couldn’t process the evidence. Try different files.",
        );
    } finally {
      clearTimeout(timeout);
      active.current = null;
      setStatus("");
    }
  }

  return (
    <main className="walk live">
      <header>
        <Brand />
        <button type="button" className="secondary" onClick={examples}>
          <BookOpen /> Guided examples
        </button>
      </header>
      <div className="tour-intro">
        <div>
          <small>LIVE INVESTIGATION</small>
          <h1>Investigate a furniture claim</h1>
          <p>
            Check a photo and invoice against the demo catalog and warranty.
          </p>
        </div>
        <span>
          <LockKeyhole /> Files stay on this device
        </span>
      </div>
      <div className="tour-grid">
        <form
          className="panel live-form"
          onSubmit={(e) => {
            e.preventDefault();
            void investigate();
          }}
          onChangeCapture={changed}
        >
          <div className="line">
            <h2>Claim details</h2>
            <button type="button" className="live-link" onClick={reset}>
              <RotateCcw /> Clear
            </button>
          </div>
          <fieldset disabled={!!status}>
            <label>
              Product
              <select
                value={product.sku}
                onChange={(e) => {
                  const p = catalog.products.find(
                    (p) => p.sku === e.target.value,
                  )!;
                  setProduct(p);
                  setPart(p.parts[0]);
                  setMissing(false);
                }}
              >
                {catalog.products.map((p) => (
                  <option key={p.sku} value={p.sku}>
                    {p.name} · {p.sku}
                  </option>
                ))}
              </select>
            </label>
            <div className="live-pair">
              <label>
                Component
                <select
                  value={part.sku}
                  onChange={(e) => {
                    setPart(
                      product.parts.find((p) => p.sku === e.target.value)!,
                    );
                    setMissing(false);
                  }}
                >
                  {product.parts.map((p) => (
                    <option key={p.sku} value={p.sku}>
                      {p.name}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                Claim order ID
                <input
                  maxLength={32}
                  placeholder="ORD-84167"
                  value={order}
                  onChange={(e) => setOrder(e.target.value)}
                />
              </label>
            </div>
            <label>
              What happened?
              <textarea
                rows={2}
                maxLength={800}
                value={notes}
                placeholder="Describe the damage or missing part"
                onChange={(e) => setNotes(e.target.value)}
              />
            </label>
            <label className="live-check">
              <input
                type="checkbox"
                checked={missing}
                onChange={(e) => setMissing(e.target.checked)}
              />{" "}
              This component is missing
            </label>
            <div className="live-pair">
              <Upload
                photo
                file={photo}
                onChange={(file) => attach(file, true)}
              />
              <Upload file={invoice} onChange={(file) => attach(file, false)} />
            </div>
            <small>
              Up to 4 MB each. English invoices, up to 3 pages. Look for Order
              ID, SKU and Date (YYYY-MM-DD) on separate lines.
            </small>
            <button className="primary" disabled={!photo && !invoice}>
              <ScanSearch /> Run investigation
            </button>
          </fieldset>
          {status && (
            <div className="line live-status" role="status">
              <span>{status}</span>
              <button
                type="button"
                className="live-link"
                onClick={() => active.current?.abort()}
              >
                Cancel
              </button>
            </div>
          )}
          {error && (
            <p className="live-error" role="alert">
              {error}
            </p>
          )}
          <small>
            The first photo check loads about 104 MB of AI files. Use Wi-Fi.
            Processing speed depends on your device.
          </small>
        </form>
        <section
          className="tour-column live-output"
          tabIndex={-1}
          ref={output}
          aria-label="Investigation result"
        >
          {run ? (
            <Results run={run} catalog={catalog} preview={preview} />
          ) : (
            <>
              <div className="panel live-intro">
                <h2>Try a cracked chair leg</h2>
                <p>
                  Can one part solve the problem? Load the two sample files,
                  then run the models on your device.
                </p>
                <div className="tour-photos">
                  <figure>
                    <Image
                      src={chair}
                      alt="Catalog chair"
                      width={340}
                      height={230}
                    />
                    <figcaption>Catalog · AAR-01</figcaption>
                  </figure>
                  <figure>
                    <Image
                      src={split}
                      alt="Sample split chair leg"
                      width={340}
                      height={230}
                    />
                    <figcaption>Sample photo</figcaption>
                  </figure>
                </div>
                <button
                  type="button"
                  className="secondary"
                  disabled={!!status}
                  onClick={sample}
                >
                  Load sample files <ArrowRight />
                </button>
              </div>
              <div className="panel live-guide">
                <h3>
                  <BookOpen /> Prefer a walkthrough?
                </h3>
                <p>
                  Explore four recorded examples, compare decisions and download
                  reports without loading the model.
                </p>
                <button type="button" className="live-link" onClick={examples}>
                  Explore examples <ChevronRight />
                </button>
              </div>
            </>
          )}
        </section>
      </div>
      <footer>
        Fictional catalog and policy · Human approval required ·{" "}
        <a href="https://github.com/LegendaryAkshat/ResolveIQ">GitHub</a>
      </footer>
    </main>
  );
}

function Results({
  run,
  catalog,
  preview,
}: {
  run: Run;
  catalog: Catalog;
  preview: string;
}) {
  const { claim, evidence, seconds } = run;
  const { part, product } = claim;
  const { invoice, photo } = evidence;
  const verdict = decide(claim, evidence, catalog);
  return (
    <>
      <section className="panel tour-verdict" aria-live="polite">
        <div className="line">
          <small>RECOMMENDATION</small>
          <small>{seconds.toFixed(1)} s on device</small>
        </div>
        <h2>{verdict.title}</h2>
        <p>{verdict.reason}</p>
        {"cost" in verdict && typeof verdict.cost === "number" && (
          <div className="tour-cost">
            <div>
              <small>Whole item</small>
              <strong>{money(product.replacement_cost)}</strong>
            </div>
            <div>
              <small>Part</small>
              <strong>{money(verdict.cost)}</strong>
            </div>
            <div>
              <small>Difference</small>
              <strong>{money(product.replacement_cost - verdict.cost)}</strong>
            </div>
          </div>
        )}
        <small>
          Illustrative guidance only. Check the evidence before acting. No claim
          or reservation was created.
        </small>
      </section>
      <section className="panel tour-claim live-evidence">
        <h3>Photo analysis</h3>
        {photo && preview && (
          <div className="tour-photos">
            <figure>
              <Image
                unoptimized
                src={"/ResolveIQ/" + product.image + ".webp"}
                alt={product.name}
                width={340}
                height={230}
              />
              <figcaption>Catalog · {product.sku}</figcaption>
            </figure>
            <figure>
              <Image
                unoptimized
                src={preview}
                alt="Claim evidence"
                width={340}
                height={230}
              />
              <figcaption>Claim photo</figcaption>
            </figure>
          </div>
        )}
        {photo ? (
          <>
            <p>
              {signals[photo.label]} ·{" "}
              {photo.mismatch
                ? "Possible product mismatch"
                : photo.damage
                  ? "Consistent damage signals"
                  : "Needs visual verification"}
            </p>
            <dl>
              <dt>Catalog similarity</dt>
              <dd>{(photo.similarity * 100).toFixed(1)}%</dd>
              <dt>CLIP prompt</dt>
              <dd>{signals[photo.prompt]}</dd>
              <dt>Classifier margin</dt>
              <dd>{photo.margin.toFixed(2)}</dd>
            </dl>
            <small>
              CLIP compares a full view and center crop. Similarity measures
              resemblance to the catalog. The margin is the gap between the top
              two defect scores.
            </small>
          </>
        ) : (
          <p>No product photo supplied.</p>
        )}
        <h3>Invoice {invoice && "· " + invoice.method}</h3>
        {invoice ? (
          <dl>
            <dt>Order ID</dt>
            <dd>{invoice.order || "Unverified"}</dd>
            <dt>Product SKU</dt>
            <dd>{invoice.sku || "Unverified"}</dd>
            <dt>Purchase date</dt>
            <dd>{invoice.purchased || "Unverified"}</dd>
          </dl>
        ) : (
          <p>No invoice supplied.</p>
        )}
        <h3>Part and warranty</h3>
        <p>
          {part.sku} · {part.initial_stock} in stock. {part.step}
        </p>
        {catalog.policies
          .filter((p) => verdict.refs.includes(p.ref))
          .map((p) => (
            <details key={p.ref}>
              <summary>
                {p.ref} · {p.title}
              </summary>
              <p>{p.text}</p>
            </details>
          ))}
      </section>
    </>
  );
}
