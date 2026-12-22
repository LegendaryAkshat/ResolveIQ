import { useEffect, useState } from "react";
import Image from "next/image";
import { ScanSearch } from "lucide-react";
import { api, type Case, type ProductMatch } from "./data";
import { PhotoSummary } from "./evidence";
import { Attachment } from "./new-case";

type Photo = Case["photo"];

export function PhotoComparison({
  photo,
  source,
  sku,
  fallback,
}: {
  photo: Photo;
  source: File | string;
  sku: string;
  fallback?: string;
}) {
  const reference = photo.reference || fallback;
  const [preview, setPreview] = useState("");
  useEffect(() => {
    if (typeof source === "string") return;
    const reader = new FileReader();
    reader.onload = () => setPreview(String(reader.result));
    reader.readAsDataURL(source);
    return () => reader.abort();
  }, [source]);
  const upload = typeof source === "string" ? source : preview;
  return (
    <section className="panel inspection">
      <h3>
        <ScanSearch /> Photo comparison
      </h3>
      <div className="pair">
        <figure>
          {upload && (
            <Image
              src={upload}
              alt="Submitted photo"
              width={200}
              height={170}
              unoptimized
            />
          )}
          <figcaption>Submitted photo</figcaption>
        </figure>
        {reference && (
          <figure>
            <Image
              src={reference}
              alt="Catalog reference"
              width={200}
              height={170}
            />
            <figcaption>Catalog · {sku}</figcaption>
          </figure>
        )}
      </div>
      <PhotoSummary photo={photo} />
    </section>
  );
}

export function MerchantComparison({ matches }: { matches: ProductMatch[] }) {
  const [sku, setSku] = useState(matches.length === 1 ? matches[0].sku : "");
  const [file, setFile] = useState<File | null>(null);
  const [result, setResult] = useState<Photo>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function compare() {
    if (!file || !sku) return;
    const form = new FormData();
    form.set("product", sku);
    form.set("photo", file);
    setBusy(true);
    setError("");
    setResult(undefined);
    try {
      setResult(await api<Photo>("lab/photo", { method: "POST", body: form }));
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <>
      <fieldset className="compare-upload" disabled={busy}>
        <label>
          Compare with
          <select
            value={sku}
            onChange={(event) => {
              setSku(event.target.value);
              setResult(undefined);
              setError("");
            }}
          >
            <option value="">Choose a scanned product</option>
            {matches.map((m) => (
              <option key={m.sku} value={m.sku}>
                {m.sku} · {m.name}
              </option>
            ))}
          </select>
        </label>
        <Attachment
          name="photo"
          label="Customer photo"
          description="PNG, JPEG or WebP · Up to 4 MB"
          accept="image/png,image/jpeg,image/webp"
          onSelect={(image) => {
            setFile(image);
            setResult(undefined);
            setError("");
          }}
        />
        <button className="primary" disabled={!sku || !file} onClick={compare}>
          {busy ? "Comparing…" : "Compare photo"}
        </button>
      </fieldset>
      {error && <p role="alert">{error}</p>}
      {result && file && (
        <PhotoComparison source={file} photo={result} sku={sku} />
      )}
    </>
  );
}
