"use client";

import {
  useEffect,
  useRef,
  useState,
  useSyncExternalStore,
  type ComponentProps,
} from "react";
import Image from "next/image";
import {
  ArrowRight,
  BookOpen,
  FileText,
  ImagePlus,
  LockKeyhole,
  ScanSearch,
  RotateCcw,
  CirclePlay,
  ClipboardCheck,
  FileSearch,
  Boxes,
  X,
} from "lucide-react";
import { Brand } from "../../app/brand";
import { Results } from "./results";
import Walkthrough from "../../app/walkthrough";
import claims from "../claims.json";
import {
  DecisionEngine,
  type Catalog,
  type Product,
  type Measurement,
  type Run,
} from "./decision";
import {
  imageTypes,
  withMediaType,
  maxBytes,
  maxPhotoBytes,
  inspect,
  scanInvoice,
} from "./scan";

type Intake = {
  product: Product;
  reported: string;
  order: string;
  notes: string;
  stock: string;
  photos: File[];
  invoice?: File;
};

type Samples = ComponentProps<typeof Walkthrough>["samples"];
// The exported HTML can be interactive-looking before React has wired up taps.
const subscribe = () => () => {};
const today = () => new Date().toISOString().slice(0, 10);
const samplePhoto = (name: string) =>
  "/ResolveIQ/sample-photos/" + name + ".webp";

export function DemoApp({
  samples,
  catalog,
}: {
  samples: Samples;
  catalog: Catalog;
}) {
  const [guided, setGuided] = useState(false);
  const [version, setVersion] = useState(0);
  // Keep the sequence when Clear resets the form or a visitor opens the guide.
  const [nextSample, setNextSample] = useState(0);
  if (guided)
    return <Walkthrough samples={samples} onLive={() => setGuided(false)} />;
  return (
    <Live
      key={version}
      catalog={catalog}
      nextSample={nextSample}
      onSample={(index) => setNextSample((index + 1) % claims.length)}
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
    ".jpg",
    ".jpeg",
    ".png",
    ".webp",
    ...(photo ? [] : ["application/pdf", "text/plain", ".pdf", ".txt"]),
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
            if (file.length) onChange(file.map(withMediaType));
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
  nextSample,
  onSample,
  reset,
  examples,
}: {
  catalog: Catalog;
  nextSample: number;
  onSample: (index: number) => void;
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
  const [loaded, setLoaded] = useState<number>();
  const shown = loaded ?? nextSample;
  const example = claims[shown];
  const featured = catalog.products.find((item) => item.sku === example.sku)!;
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
  const form = useRef<HTMLFormElement>(null);
  const hydrated = useSyncExternalStore(
    subscribe,
    () => true,
    () => false,
  );
  const [measured] = useState(() => new WeakMap<File, Measurement>());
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
      const limit =
        isPhoto && file.type === "image/jpeg" ? maxPhotoBytes : maxBytes;
      if (!file.size || file.size > limit)
        return setError(
          `Each file must be nonempty. JPEG photos can be up to 8 MB. Other files must be at most 4 MB.`,
        );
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
  async function sample(index: number, runNow = false) {
    if (active.current) return;
    const item = claims[index];
    const product = catalog.products.find((p) => p.sku === item.sku)!;
    setError("");
    setStatus("Opening the sample files…");
    const controller = new AbortController();
    active.current = controller;
    const deadline = setTimeout(() => controller.abort("timeout"), 20000);
    let claim: Intake;
    try {
      const response = await fetch(samplePhoto(item.photo), {
        signal: controller.signal,
      });
      if (!response.ok) throw new Error();
      const blob = await response.blob();
      // Local servers can deliver WebP as application/octet-stream.
      const bitmap = await createImageBitmap(blob);
      bitmap.close();
      controller.signal.throwIfAborted();
      const reported = today();
      const purchased = new Date(Date.parse(reported) - item.days * 86400000)
        .toISOString()
        .slice(0, 10);
      const invoiceLines = [
        `Order ID: ${item.invoiceOrder ?? item.order}`,
        `SKU: ${item.sku}`,
      ];
      if (!item.invoiceMissing) invoiceLines.push(`Date: ${purchased}`);
      claim = {
        product,
        stock: item.stock ?? "catalog",
        reported,
        order: item.order,
        notes: item.notes,
        photos: [
          new File([blob], item.photo + ".webp", { type: "image/webp" }),
        ],
        invoice: new File(
          [invoiceLines.join("\n")],
          (index === 0 ? "chair" : item.photo) + "-invoice.txt",
          { type: "text/plain" },
        ),
      };
    } catch {
      if (!controller.signal.aborted || controller.signal.reason === "timeout")
        setError("Couldn’t open the sample files. Please retry.");
      return;
    } finally {
      clearTimeout(deadline);
      active.current = null;
      setStatus("");
    }
    changed();
    setLoaded(index);
    onSample(index);
    setProduct(claim.product);
    setStock(claim.stock);
    setReported(claim.reported);
    setOrder(claim.order);
    setNotes(claim.notes);
    setPhotos(claim.photos);
    setInvoice(claim.invoice);
    if (window.innerWidth <= 800)
      form.current?.scrollIntoView({ block: runNow ? "end" : "start" });
    if (runNow) await investigate(claim);
  }

  async function investigate(claim: Intake) {
    if (active.current) return;
    changed();
    const { order, product, notes, reported, stock, photos, invoice } = claim;
    const start = performance.now();
    const controller = new AbortController();
    const { signal } = controller;
    active.current = controller;
    let timeout: ReturnType<typeof setTimeout> | undefined;
    const progress = (text: string) => {
      if (signal.aborted) return;
      // A slow transfer can take several minutes and still be making progress.
      clearTimeout(timeout);
      timeout = setTimeout(() => controller.abort("timeout"), 180000);
      setStatus(text);
    };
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
      const [views] = await Promise.all([
        inspect(photos, progress, signal, measured),
        photos.length ? rules.prepare(signal) : undefined,
      ]);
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
      controller.abort();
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
        <div className="live-actions">
          <a
            aria-label="Watch demo"
            className="live-video"
            href="./resolveiq.mp4"
            target="_blank"
            rel="noreferrer"
          >
            <CirclePlay /> Watch demo
          </a>
          <button
            type="button"
            className="secondary"
            disabled={!hydrated}
            onClick={examples}
          >
            <BookOpen /> Guided examples
          </button>
        </div>
      </header>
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
      <div className="tour-intro">
        <div>
          <h1>Investigate a furniture claim</h1>
          <p>
            Check a complaint against the photos, invoice, warranty and stock.
          </p>
        </div>
        <span>
          <LockKeyhole /> Files stay on this device
        </span>
      </div>
      <div className={run ? "tour-grid" : "tour-grid live-start"}>
        <form
          ref={form}
          className="panel live-form"
          onSubmit={(e) => {
            e.preventDefault();
            void investigate({
              order,
              product,
              notes,
              reported,
              stock,
              photos,
              invoice,
            });
          }}
          onChangeCapture={changed}
        >
          <div className="line">
            <h2>Claim details</h2>
            <button
              type="button"
              className="live-link"
              disabled={!hydrated}
              onClick={reset}
            >
              <RotateCcw /> Clear
            </button>
          </div>
          <fieldset disabled={!hydrated || !!status}>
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
              Up to 3 photos. JPEG photos up to 8 MB, other files up to 4 MB.
              English invoices up to 3 pages. Include Order ID, SKU and Date
              (YYYY-MM-DD) on separate lines.
            </small>
            <button
              className="primary"
              disabled={!photos.length && !invoice && !notes.trim()}
            >
              <ScanSearch /> Run investigation
            </button>
          </fieldset>
          {error && (
            <p className="live-error" role="alert">
              {error}
            </p>
          )}
          <small className="live-size">
            First photo check downloads about 78 MB. Invoice OCR loads
            separately.
          </small>
        </form>
        <section
          className="tour-column live-output"
          tabIndex={-1}
          ref={output}
          aria-label="Investigation result"
        >
          {run ? (
            <>
              <div className="line sample-next">
                <small>
                  Next sample · {nextSample + 1} of {claims.length}
                </small>
                <button
                  type="button"
                  className="live-link"
                  disabled={!!status}
                  onClick={() => void sample(nextSample)}
                >
                  Load sample files <ArrowRight />
                </button>
              </div>
              <Results
                run={run}
                catalog={catalog}
                preview={preview}
                firstPhoto={photos[0]}
              />
            </>
          ) : (
            <>
              <div className="panel live-intro">
                <small aria-live="polite">
                  Sample {shown + 1} of {claims.length} · {example.sku}
                </small>
                <h2>{example.title}</h2>
                <div className="tour-photos">
                  <figure>
                    <Image
                      src={"/ResolveIQ/" + featured.image + ".webp"}
                      alt={featured.name}
                      width={340}
                      height={230}
                    />
                    <figcaption>Catalog {featured.image}</figcaption>
                  </figure>
                  <figure>
                    <Image
                      src={samplePhoto(example.photo)}
                      alt={example.title}
                      width={340}
                      height={230}
                    />
                    <figcaption>Customer photo</figcaption>
                  </figure>
                </div>
                <p>
                  {loaded === undefined
                    ? "Run this claim or load its files to edit them. Each new load opens a different sample."
                    : "Files loaded. Run this sample or load the next claim."}
                </p>
                <div className="sample-actions">
                  <button
                    type="button"
                    className="primary"
                    disabled={!hydrated || !!status}
                    onClick={() => void sample(shown, true)}
                  >
                    Run sample <ArrowRight />
                  </button>
                  <button
                    type="button"
                    className="secondary"
                    disabled={!hydrated || !!status}
                    onClick={() => void sample(nextSample)}
                  >
                    Load sample files
                  </button>
                </div>
                <small>
                  About 78 MB on first run. Guided examples skip the download.
                </small>
              </div>
              <div className="panel live-guide">
                <h3>What the agent gets</h3>
                <ul>
                  <li>
                    <FileSearch /> Photo findings and invoice checks
                  </li>
                  <li>
                    <Boxes /> Part availability and replacement costs
                  </li>
                  <li>
                    <ClipboardCheck /> A recommendation and a customer reply to
                    review
                  </li>
                </ul>
              </div>
            </>
          )}
        </section>
      </div>
      <footer>
        Fictional catalog and policy · Human approval required ·{" "}
        <a href="https://github.com/LegendaryAkshat/ResolveIQ">GitHub</a> ·{" "}
        <a href="./workspace.html" target="_blank" rel="noreferrer">
          Workspace sign-in
        </a>
      </footer>
    </main>
  );
}
