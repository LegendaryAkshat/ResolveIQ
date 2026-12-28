import { useRef, useState, type FormEvent } from "react";
import Image from "next/image";
import { FileText, ImagePlus, LoaderCircle, ScanSearch, X } from "lucide-react";
import {
  api,
  loadSample,
  type Case,
  type Invoice,
  type Workspace,
} from "./data";
import { InvoicePreview } from "./invoice-items";
import { Dialog } from "./shared";

export function Attachment({
  name,
  label,
  accept,
  description,
  onSelect,
  multiple = false,
}: {
  name: string;
  label: string;
  accept: string;
  description: string;
  onSelect?: (file: File | null, files: File[]) => void;
  multiple?: boolean;
}) {
  const input = useRef<HTMLInputElement>(null);
  const [filename, setFilename] = useState("");
  function select(file: File | null) {
    const count = input.current?.files?.length ?? 0;
    setFilename(count > 1 ? count + " views selected" : file?.name || "");
    onSelect?.(file, file ? Array.from(input.current?.files ?? []) : []);
  }
  return (
    <div className="upload-field">
      <label className="upload">
        {name === "invoice" ? <FileText /> : <ImagePlus />}
        <strong>{label}</strong>
        <span>{filename || description}</span>
        <input
          ref={input}
          type="file"
          multiple={multiple}
          name={name}
          aria-label={label}
          accept={accept}
          onChange={(e) => select(e.target.files?.[0] ?? null)}
        />
      </label>
      {filename && (
        <button
          type="button"
          className="remove-file"
          aria-label={"Remove " + label.toLowerCase()}
          onClick={() => {
            if (input.current) input.current.value = "";
            select(null);
          }}
        >
          <X />
        </button>
      )}
    </div>
  );
}

export function CaseForm({
  data,
  done,
  close,
  existing,
}: {
  data: Workspace;
  done: (item: Case) => void;
  close: () => void;
  existing?: Case;
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [sample, setSample] = useState<"invoice" | "mixup" | null>(null);
  const [hasPhoto, setHasPhoto] = useState(false);
  const [order, setOrder] = useState("");
  const [choice, setChoice] = useState("");
  const [name, setName] = useState("");
  const [text, setText] = useState("");
  const [invoice, setInvoice] = useState<File | null>(null);
  const [bill, setBill] = useState<Invoice>();
  const matches = bill?.catalog_matches ?? [];
  const single =
    matches.length === 1 &&
    matches[0].via !== "Check OCR" &&
    !bill?.conflicts?.includes("product") &&
    (!bill?.product || bill.product === matches[0].sku);
  const sku =
    choice ||
    (single ? matches[0].sku : matches.length ? "" : data.products[0].sku);

  function chooseProduct(value: string) {
    setChoice(value);
    setSample(null);
  }

  function attachInvoice(file: File | null) {
    if (matches.some((m) => m.sku === choice)) setChoice("");
    setInvoice(file);
    setBill(undefined);
    setSample(null);
  }

  function example(kind: "hardware" | "mixup" | "shortage") {
    const examples = {
      hardware: [
        "Aman Shah",
        "LYN-02",
        "I unpacked the desk this morning and the hardware kit is missing. Can you send the bolts separately?",
      ],
      mixup: [
        "Nina Shah",
        "AAR-01",
        "The front right leg split when I unpacked the chair. Can you send a replacement leg?",
      ],
      shortage: [
        "Sara Mehta",
        "NOL-03",
        "One seat cushion is missing from the sofa. Can you send a matching cushion without collecting the whole sofa?",
      ],
    };
    const [customer, product, message] = examples[kind];
    setSample(kind === "mixup" ? "mixup" : "invoice");
    setName(customer);
    setOrder("ORD-" + Math.floor(100000 + Math.random() * 900000));
    setChoice(product);
    setText(message);
  }
  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = new FormData(e.currentTarget);
    if (existing) form.set("version", String(existing.version));
    if (sample) form.set("example", "true");
    if (!(form.get("photo") as File)?.size) form.delete("photo");
    const images = form.getAll("photo");
    if (images.length > 3) {
      setError("Choose up to three product photos.");
      return;
    }
    if (
      images.some((file) => file instanceof File && file.size > 4 * 1024 * 1024)
    ) {
      setError("Each photo must be at most 4 MB.");
      return;
    }
    if (!invoice) {
      form.delete("invoice");
      if (sample) {
        const lines = [
          "Demo invoice",
          "Order ID: " + order,
          "SKU: " + sku,
          "Date: " + new Date().toISOString().slice(0, 10),
        ];
        form.set("invoice", new Blob([lines.join("\n")]), "example.txt");
      }
    }
    setError("");
    setBusy(true);
    try {
      if (sample === "mixup")
        form.set(
          "photo",
          await loadSample("/inspection/sofa.webp"),
          "sofa.webp",
        );
      const path = existing ? "cases/" + existing.id + "/evidence" : "cases";
      done(await api<Case>(path, { method: "POST", body: form }));
    } catch (err) {
      setError((err as Error).message);
      setBusy(false);
    }
  }
  return (
    <Dialog
      title={existing ? "Add evidence" : "New case"}
      close={() => {
        if (!busy) close();
      }}
    >
      <form onSubmit={submit}>
        {existing ? (
          <p>
            Attach new evidence for {existing.order}. A new file replaces the
            corresponding attachment. The investigation will refresh the draft
            reply.
          </p>
        ) : (
          <>
            <div className="line helper examples">
              Use fictional customer details.
              <div className="tools">
                <button
                  type="button"
                  className="link"
                  onClick={() => example("hardware")}
                  disabled={!!invoice || hasPhoto}
                >
                  Load example
                </button>
                <button
                  type="button"
                  className="link"
                  onClick={() => example("shortage")}
                  disabled={!!invoice || hasPhoto}
                >
                  Out of stock
                </button>
                {data.vision && (
                  <button
                    type="button"
                    className="link"
                    onClick={() => example("mixup")}
                    disabled={!!invoice || hasPhoto}
                  >
                    Photo mix-up
                  </button>
                )}
              </div>
            </div>
            <div className="pair">
              <label>
                Customer name
                <input
                  name="customer"
                  required
                  minLength={2}
                  maxLength={80}
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  placeholder="Full name"
                />
              </label>
              <label>
                Order ID
                <input
                  name="order"
                  required
                  pattern="[A-Za-z0-9][A-Za-z0-9\-]{2,31}"
                  value={order}
                  onChange={(e) => {
                    setOrder(e.target.value);
                    setSample(null);
                  }}
                  placeholder="ORD-48291"
                />
              </label>
            </div>
            <label>
              Product
              <select
                name="product"
                value={sku}
                required
                onChange={(e) => chooseProduct(e.target.value)}
              >
                {!sku && <option value="">Choose an invoice product</option>}
                {matches.map((m) => (
                  <option key={m.sku} value={m.sku}>
                    {m.sku} · {m.name}
                  </option>
                ))}
                {data.products.map((p) => (
                  <option key={p.sku} value={p.sku}>
                    {p.name} · {p.sku}
                  </option>
                ))}
              </select>
            </label>
            <label>
              Customer complaint
              <textarea
                name="complaint"
                value={text}
                onChange={(e) => setText(e.target.value)}
                required
                minLength={8}
                rows={4}
                maxLength={3000}
                placeholder="Paste the customer’s message here..."
              />
            </label>
          </>
        )}
        <div className="pair">
          {sample === "mixup" ? (
            <div className="sample-file upload-field">
              <Image
                src="/inspection/sofa.webp"
                width={86}
                height={58}
                alt="Sofa"
              />
              <strong>Sample photo · Sofa</strong>
              <button
                type="button"
                className="remove-file"
                aria-label="Remove product photo"
                onClick={() => setSample("invoice")}
              >
                <X />
              </button>
            </div>
          ) : (
            <Attachment
              name="photo"
              multiple
              label="Product photo"
              onSelect={(file) => setHasPhoto(!!file)}
              accept="image/png,image/jpeg,image/webp"
              description="Up to 3 angles · 4 MB each"
            />
          )}
          <Attachment
            name="invoice"
            label="Invoice"
            onSelect={attachInvoice}
            accept=".pdf,.txt,image/png,image/jpeg,image/webp"
            description={
              sample ? "Example invoice attached" : "PDF, TXT or image"
            }
          />
        </div>
        {invoice && (
          <div aria-live="polite">
            <InvoicePreview
              file={invoice}
              onRead={setBill}
              onUse={existing ? undefined : chooseProduct}
              claim={{
                order: existing?.order ?? order,
                product: existing?.product ?? sku,
                reported:
                  existing?.created.slice(0, 10) ??
                  new Date().toISOString().slice(0, 10),
              }}
            />
            {matches.some((m) => m.sku === sku) && (
              <p className="helper">
                A specialist will check warranty coverage, parts and stock for
                this product.
              </p>
            )}
          </div>
        )}
        <p className="helper">
          Up to 4 MB per file.{" "}
          {!invoice &&
            "Upload a PDF (1–3 pages) or a clear image to extract model numbers and descriptions. Scans use local OCR. "}
          Use separate lines for Order ID, SKU and Date. Use YYYY-MM-DD to avoid
          ambiguity. Dates like 03/04/2026 need review.{" "}
          {data.vision
            ? "Photos are analyzed locally."
            : "Photo analysis is offline. Damage photos will need human review."}
        </p>
        {error && <p role="alert">{error}</p>}
        <button
          className="primary wide"
          disabled={busy || (!!invoice && !bill)}
        >
          {busy ? <LoaderCircle className="spin" /> : <ScanSearch />}
          {busy
            ? "Investigating…"
            : existing
              ? "Recheck evidence"
              : "Investigate case"}
        </button>
      </form>
    </Dialog>
  );
}
