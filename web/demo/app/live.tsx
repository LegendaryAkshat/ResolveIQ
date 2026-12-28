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
import { Results } from "./results";
import Walkthrough from "../../app/walkthrough";
import chair from "../../public/products/chair.webp";
import split from "../../public/products/split.webp";
import { DecisionEngine, type Catalog, type Run } from "./decision";
import { imageTypes, maxBytes, inspect, scanInvoice } from "./scan";

type Samples = ComponentProps<typeof Walkthrough>["samples"];
const today = () => new Date().toISOString().slice(0, 10);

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
  file?: File[];
  onChange: (files: File[]) => void;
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
            {(file?.length === 1
              ? file[0].name
              : file?.length
                ? file.length + " views"
                : "") || (photo ? "JPEG, PNG or WebP" : "PDF, image or TXT")}
          </small>
        </span>
        <input
          type="file"
          aria-label={label}
          multiple={photo}
          accept={accept}
          onChange={(e) => {
            const file = Array.from(e.target.files ?? []);
            e.target.value = "";
            if (file.length) onChange(file);
          }}
        />
      </label>
      {!!file?.length && (
        <button
          type="button"
          aria-label={"Remove " + label}
          onClick={() => onChange([])}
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
  const choices = [
    ...catalog.products,
    ...catalog.merchants.map((p) => ({
      ...p,
      parts: [],
      image: "",
      replacement_cost: 0,
    })),
  ];
  const [product, setProduct] = useState(choices[0]);
  const [reported, setReported] = useState(today);
  const [stock, setStock] = useState("catalog");
  const [order, setOrder] = useState("");
  const [notes, setNotes] = useState("");
  const [photos, setPhotos] = useState<File[]>([]);
  const [invoice, setInvoice] = useState<File>();
  const [run, setRun] = useState<Run>();
  const [preview, setPreview] = useState<string[]>([]);
  useEffect(
    () => () => preview.forEach((url) => URL.revokeObjectURL(url)),
    [preview],
  );
  const [status, setStatus] = useState("");
  const [error, setError] = useState("");
  const active = useRef<AbortController | null>(null);
  const output = useRef<HTMLElement>(null);
  const [rules] = useState(() => new DecisionEngine());
  useEffect(
    () => () => {
      active.current?.abort();
      rules.close();
    },
    [rules],
  );
  useEffect(() => {
    if (run) {
      output.current?.focus({ preventScroll: true });
      if (window.innerWidth <= 800) output.current?.scrollIntoView();
    }
  }, [run]);

  function changed() {
    setRun(undefined);
    setPreview([]);
    setError("");
  }
  function attach(files: File[], isPhoto: boolean) {
    changed();
    if (isPhoto) setPhotos([]);
    else setInvoice(undefined);
    if (files.length > 3)
      return setError("Choose up to three distinct product photos.");
    for (const file of files) {
      if (!file.size || file.size > maxBytes)
        return setError("Each file must be nonempty and at most 4 MB.");
      if (
        !imageTypes.includes(file.type) &&
        (isPhoto || !["application/pdf", "text/plain"].includes(file.type))
      )
        return setError(
          "Unsupported file. Choose an image for the photo or an image, PDF or TXT for the invoice.",
        );
    }
    if (isPhoto) setPhotos(files);
    else setInvoice(files[0]);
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
      setStock("catalog");
      setReported(today());
      setOrder("ORD-84167");
      setNotes("The front left leg arrived with a deep crack.");
      setPhotos([new File([blob], "split-leg.webp", { type: "image/webp" })]);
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
    try {
      if (!/^[A-Z0-9][A-Z0-9-]{2,31}$/i.test(order.trim()))
        throw new Error(
          "Enter a claim order ID with 3–32 letters, numbers or hyphens.",
        );
      if (notes.trim().length < 8)
        throw new Error(
          "Describe the issue and component in at least 8 characters.",
        );
      progress("Checking your files…");
      const document = invoice
        ? await scanInvoice(invoice, progress, signal)
        : undefined;
      signal.throwIfAborted();
      progress("Preparing the photo model…");
      const views = await inspect(photos, product.image, progress, signal);
      progress(
        "Checking the component, warranty, safety and replacement options…",
      );
      const decision = await rules.decide(
        { order, notes, reported, sku: product.sku, stock },
        views,
        document,
        signal,
      );
      signal.throwIfAborted();
      setPreview(photos.map((file) => URL.createObjectURL(file)));
      setRun({
        ...decision,
        product,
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
                  setProduct(choices.find((p) => p.sku === e.target.value)!);
                  setStock("catalog");
                }}
              >
                {choices.map((p) => (
                  <option key={p.sku} value={p.sku}>
                    {p.name} · {p.sku}
                  </option>
                ))}
              </select>
            </label>
            <div className="live-pair">
              <label>
                Reported on
                <input
                  type="date"
                  required
                  value={reported}
                  onChange={(e) => setReported(e.target.value)}
                />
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
                maxLength={3000}
                value={notes}
                placeholder="e.g. The front left leg arrived cracked."
                onChange={(e) => setNotes(e.target.value)}
              />
            </label>
            {product.parts.length > 0 ? (
              <label>
                Simulated stock
                <select
                  value={stock}
                  onChange={(e) => setStock(e.target.value)}
                >
                  <option value="catalog">Catalog stock</option>
                  <option value="restocked">Original parts restocked</option>
                  <option value="service">Original parts unavailable</option>
                  <option value="unit">Whole products only</option>
                  <option value="empty">No stock available</option>
                </select>
              </label>
            ) : (
              <small>
                Merchant sample. Attach a matching invoice for specialist
                review.
              </small>
            )}
            <div className="live-pair">
              <Upload
                photo
                file={photos}
                onChange={(files) => attach(files, true)}
              />
              <Upload
                file={invoice ? [invoice] : []}
                onChange={(files) => attach(files, false)}
              />
            </div>
            <small>
              Up to three distinct photos, 4 MB per file. English invoices, up
              to 3 pages. Look for Order ID, SKU and Date (YYYY-MM-DD) on
              separate lines.
            </small>
            <button
              className="primary"
              disabled={!photos.length && !invoice && !notes.trim()}
            >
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
            The first photo check loads about 88 MB including the decision
            engine. OCR loads separately. Processing speed depends on your
            device.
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
