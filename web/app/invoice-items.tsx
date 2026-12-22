import { useEffect, useState } from "react";
import { LoaderCircle, TriangleAlert } from "lucide-react";
import { api, type Invoice } from "./data";

export function InvoiceItems({ invoice }: { invoice: Invoice }) {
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

type Preview = { file: File; invoice: Invoice } | { file: File; error: string };

export function InvoicePreview({ file }: { file: File }) {
  const [result, setResult] = useState<Preview | null>(null);
  const textOnly = /\.txt$/i.test(file.name);
  const validSize = file.size > 0 && file.size <= 4 * 1024 * 1024;
  useEffect(() => {
    if (textOnly || !validSize) return;
    const controller = new AbortController();
    const form = new FormData();
    form.set("invoice", file);
    api<Invoice>("invoices/extract", {
      method: "POST",
      body: form,
      signal: controller.signal,
    })
      .then((invoice) => {
        if (!controller.signal.aborted) setResult({ file, invoice });
      })
      .catch((err: Error) => {
        if (!controller.signal.aborted) setResult({ file, error: err.message });
      });
    return () => controller.abort();
  }, [file, textOnly, validSize]);

  if (!validSize)
    return <p role="alert">Choose a non-empty invoice up to 4 MB.</p>;
  if (textOnly)
    return (
      <p className="helper">
        This file will be checked for order details. Choose a PDF or invoice
        image to extract items.
      </p>
    );
  if (result?.file !== file)
    return (
      <div className="line helper" role="status">
        Reading invoice items locally. Scans may take longer…{" "}
        <LoaderCircle className="spin" />
      </div>
    );
  if ("error" in result) return <p role="alert">{result.error}</p>;
  return <InvoiceItems invoice={result.invoice} />;
}
