import { useEffect, useState } from "react";
import Image from "next/image";
import { Box, Check, LoaderCircle, TriangleAlert } from "lucide-react";
import { api, type Invoice, type ProductMatch } from "./data";

function ProductPhoto({ product }: { product: ProductMatch }) {
  const [index, setIndex] = useState(0);
  const photos = product.images;
  if (!photos.length)
    return (
      <span className="missing-photo">
        <Box />
        No photo
      </span>
    );
  const src = "/api/catalog/images/" + photos[index];
  return (
    <div className="catalog-photo">
      <a
        href={src}
        target="_blank"
        rel="noreferrer"
        aria-label={"Open photo of " + product.sku}
      >
        <Image src={src} alt={product.name} width={102} height={96} />
      </a>
      {photos.length > 1 && (
        <button
          type="button"
          className="link"
          onClick={() => setIndex((index + 1) % photos.length)}
        >
          Next · {index + 1}/{photos.length}
        </button>
      )}
    </div>
  );
}

type Selection = { selected?: string; onUse?: (sku: string) => void };

export function InvoiceItems({
  invoice,
  selected,
  onUse,
}: { invoice: Invoice } & Selection) {
  const matches = invoice.catalog_matches ?? [];
  if (!matches.length) return <LineItems invoice={invoice} />;
  return (
    <>
      <section className="invoice-items" aria-label="Catalog matches">
        <div className="line">
          <strong>Catalog matches</strong>
          <small>
            {matches.length} {matches.length === 1 ? "product" : "products"}
          </small>
        </div>
        <ol tabIndex={0}>
          {matches.map((m) => (
            <li className="catalog-match" key={m.sku}>
              <ProductPhoto product={m} />
              <div>
                <strong>{m.sku}</strong>
                <p>{m.name}</p>
                <small className={m.via === "Check OCR" ? "warn" : ""}>
                  {m.via === "SKU" ? "Exact SKU" : m.via + " · " + m.code}
                </small>
                {onUse &&
                  (selected === m.sku ? (
                    <span className="success">
                      <Check /> Selected for case
                    </span>
                  ) : (
                    <button
                      className="link"
                      type="button"
                      onClick={() => onUse(m.sku)}
                    >
                      Use this product
                    </button>
                  ))}
              </div>
            </li>
          ))}
        </ol>
      </section>
      <LineItems invoice={invoice} />
    </>
  );
}

function LineItems({ invoice }: { invoice: Invoice }) {
  const items = invoice.items ?? [];
  if (!items.length && !invoice.needs_review) return null;
  return (
    <section className="invoice-items" aria-label="Extracted items">
      <div className="line">
        <strong>Extracted items</strong>
        <small>
          {items.length} {items.length === 1 ? "item" : "items"}
        </small>
      </div>
      {invoice.needs_review && (
        <p className="item-warning">
          <TriangleAlert />
          {invoice.item_note ??
            (items.length
              ? "Some items may be missing or incomplete. Check the original invoice."
              : "No model numbers could be paired with descriptions. Check the original invoice.")}
        </p>
      )}
      {items.length > 0 && (
        <ol aria-label="Product descriptions and model numbers" tabIndex={0}>
          {items.map((item, index) => (
            <li key={index}>
              <div className="line">
                <strong>Model {item.model_number}</strong>
                <small>Page {item.page}</small>
              </div>
              <p>{item.description}</p>
            </li>
          ))}
        </ol>
      )}
    </section>
  );
}

type ClaimDetails = { order: string; product: string; reported: string };

export function InvoiceComparison({
  invoice,
  order,
  product,
  reported,
}: ClaimDetails & { invoice: Invoice }) {
  const fields = [
    { key: "order", name: "Order ID", expected: order.trim().toUpperCase() },
    { key: "product", name: "Product SKU", expected: product },
    { key: "purchased", name: "Purchase date", expected: reported },
  ] as const;
  return (
    <section className="invoice-comparison" aria-label="Invoice details">
      <div className="line">
        <strong>Invoice details</strong>
        <small>{invoice.method}</small>
      </div>
      <dl>
        {fields.map(({ key, name, expected }) => {
          const value = invoice[key];
          const isDate = key === "purchased";
          let warning = "";
          if (invoice.conflicts?.includes(key)) warning = "Conflicting values";
          else if (!value) warning = "Missing or unreadable";
          else if (!expected)
            warning = key === "order" ? "Enter order ID" : "Choose a product";
          else if (isDate && value > expected) warning = "After report date";
          else if (!isDate && value !== expected)
            warning = "Expected " + expected;
          return (
            <div key={key}>
              <dt>{name}</dt>
              <dd>{value || "—"}</dd>
              <dd className={warning ? "warn" : "success"}>
                {warning ? (
                  <>
                    <TriangleAlert />
                    {warning}
                  </>
                ) : (
                  <>
                    <Check />
                    {isDate ? "On or before report" : "Matches"}
                  </>
                )}
              </dd>
            </div>
          );
        })}
      </dl>
    </section>
  );
}

type Preview = { file: File; invoice: Invoice } | { file: File; error: string };

export function InvoicePreview({
  file,
  claim,
  onRead,
  onUse,
}: {
  file: File;
  claim?: ClaimDetails;
  onRead?: (bill: Invoice) => void;
} & Selection) {
  const [result, setResult] = useState<Preview | null>(null);
  const validSize = file.size > 0 && file.size <= 4 * 1024 * 1024;
  useEffect(() => {
    if (!validSize) return;
    const controller = new AbortController();
    const form = new FormData();
    form.set("invoice", file);
    api<Invoice>("invoices/extract", {
      method: "POST",
      body: form,
      signal: controller.signal,
    })
      .then((invoice) => {
        if (!controller.signal.aborted) {
          setResult({ file, invoice });
          onRead?.(invoice);
        }
      })
      .catch((err: Error) => {
        if (!controller.signal.aborted) setResult({ file, error: err.message });
      });
    return () => controller.abort();
  }, [file, validSize, onRead]);

  if (!validSize)
    return <p role="alert">Choose a non-empty invoice up to 4 MB.</p>;
  if (result?.file !== file)
    return (
      <div className="line helper" role="status">
        Reading invoice locally. Scans may take longer…{" "}
        <LoaderCircle className="spin" />
      </div>
    );
  if ("error" in result) return <p role="alert">{result.error}</p>;
  return (
    <>
      {claim && <InvoiceComparison {...claim} invoice={result.invoice} />}
      {!claim && !result.invoice.catalog_matches?.length && (
        <p className="item-warning">
          <TriangleAlert />
          No catalog match. Check the full model code or UPC and try a clearer
          scan.
        </p>
      )}
      <InvoiceItems
        invoice={result.invoice}
        selected={claim?.product}
        onUse={onUse}
      />
    </>
  );
}
