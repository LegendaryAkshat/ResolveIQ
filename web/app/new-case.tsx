import { useState, type FormEvent } from "react";
import { FileText, ImagePlus, LoaderCircle, ScanSearch } from "lucide-react";
import { api, type Case, type Workspace } from "./data";
import { Dialog } from "./shared";

function Attachment({
  name,
  label,
  accept,
  description,
}: {
  name: string;
  label: string;
  accept: string;
  description: string;
}) {
  const [file, setFile] = useState("");
  return (
    <label className="upload">
      {name === "invoice" ? <FileText /> : <ImagePlus />}
      <strong>{label}</strong>
      <span>{file || description}</span>
      <input
        type="file"
        name={name}
        accept={accept}
        onChange={(e) => setFile(e.target.files?.[0]?.name || "")}
      />
    </label>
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
  const [sample, setSample] = useState(false);
  const [order, setOrder] = useState("");
  const [sku, setSku] = useState(data.products[0].sku);
  const [name, setName] = useState("");
  const [text, setText] = useState("");
  function example() {
    setSample(true);
    setName("Aman Shah");
    setOrder("ORD-" + Math.floor(100000 + Math.random() * 900000));
    setSku("LYN-02");
    setText(
      "I unpacked the desk this morning and the hardware kit is missing. Can you send the bolts separately?",
    );
  }
  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = new FormData(e.currentTarget);
    if (existing) form.set("version", String(existing.version));
    if (sample) form.set("example", "true");
    if (!(form.get("photo") as File)?.size) form.delete("photo");
    if (!(form.get("invoice") as File)?.size) {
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
            <div className="line helper">
              Use fictional customer details.
              <button type="button" className="link" onClick={example}>
                Load example
              </button>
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
                    setSample(false);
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
                onChange={(e) => {
                  setSku(e.target.value);
                  setSample(false);
                }}
              >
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
          <Attachment
            name="photo"
            label="Product photo"
            accept="image/png,image/jpeg,image/webp"
            description="PNG, JPEG or WebP"
          />
          <Attachment
            name="invoice"
            label="Invoice"
            accept=".pdf,.txt,image/png,image/jpeg,image/webp"
            description={
              sample ? "Example invoice attached" : "PDF, TXT or image"
            }
          />
        </div>
        <p className="helper">
          Files up to 4 MB each. Include separate lines for Order ID, SKU and
          Date (YYYY-MM-DD) on the invoice.{" "}
          {data.vision
            ? "Photos are analyzed locally."
            : "Photo analysis is offline. Damage photos will need human review."}
        </p>
        {error && <p role="alert">{error}</p>}
        <button className="primary wide" disabled={busy}>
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
