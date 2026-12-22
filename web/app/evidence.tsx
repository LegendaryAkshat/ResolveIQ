import { useState } from "react";
import Image from "next/image";
import {
  Check,
  ChevronRight,
  Download,
  FileText,
  History,
  ImageIcon,
  MessageSquareText,
  ScanSearch,
  TriangleAlert,
} from "lucide-react";
import { formattedDate, productImage, type Case, type Product } from "./data";
import { InvoiceItems } from "./invoice-items";
import { Dialog } from "./shared";

export function Complaint({
  item,
  product,
  addEvidence,
}: {
  item: Case;
  product: Product;
  addEvidence: () => void;
}) {
  const [view, setView] = useState("");
  const photo = "/api/cases/" + item.id + "/files/photo";
  const reference = item.photo.reference || productImage(product);
  const bill = item.invoice;
  return (
    <section className="panel">
      <h3>
        <MessageSquareText />
        Customer complaint
      </h3>
      <p className="quote">{item.complaint}</p>
      <div className="attachments">
        {item.photo.result !== "missing" && (
          <button onClick={() => setView("Customer photo")}>
            <Image src={photo} fill alt="Customer photo" />
            <span>
              <ImageIcon />
              Photo
            </span>
          </button>
        )}
        {reference && (
          <button onClick={() => setView(product.name)}>
            <Image
              src={reference}
              alt={product.name}
              fill
              style={product.merchant ? { objectFit: "contain" } : undefined}
            />
            <span>Product</span>
          </button>
        )}
        {item.document && (
          <button
            onClick={() => setView("Invoice")}
            className="invoice-tile"
            aria-label="View invoice"
          >
            <div className="paper" aria-hidden="true">
              <b>INVOICE</b>
              <em>{item.order}</em>
              <i />
              <i />
              <i />
              <i />
            </div>
            <span>
              <FileText />
              Invoice
            </span>
          </button>
        )}
      </div>
      <div className="product-line">
        <span>{product.name}</span>
        <b>·</b>
        {product.sku}
      </div>
      {item.photo.signal && <PhotoSummary photo={item.photo} />}
      {(item.status === "Needs info" || item.status === "Waiting") && (
        <button className="secondary wide" onClick={addEvidence}>
          Add evidence
        </button>
      )}
      {view && (
        <Dialog title={view} close={() => setView("")}>
          {view === "Invoice" ? (
            <>
              <dl className="facts">
                <dt>Order ID</dt>
                <dd>{bill.order || "Unreadable"}</dd>
                <dt>Product SKU</dt>
                <dd>{bill.product || "Unreadable"}</dd>
                <dt>Purchase date</dt>
                <dd>{bill.purchased || "Unreadable"}</dd>
                <dt>Source</dt>
                <dd>
                  {bill.method}
                  {item.sample ? " · Sample invoice" : ""}
                </dd>
              </dl>
              <InvoiceItems invoice={bill} />
              <a
                className="secondary"
                href={"/api/cases/" + item.id + "/files/invoice"}
                download
              >
                <Download />
                Download original
              </a>
            </>
          ) : (
            <>
              <Image
                className="preview"
                src={view === product.name ? reference : photo}
                alt={view}
                width={550}
                height={550}
              />
              <p>
                {view === product.name
                  ? "Catalogue reference · " + product.sku
                  : item.photo.detail}
              </p>
            </>
          )}
        </Dialog>
      )}
    </section>
  );
}

const comparisonLabels = {
  similar: "Visually similar",
  uncertain: "Product uncertain",
  mismatch: "Possible wrong product",
  unavailable: "No comparison",
};

export function PhotoSummary({ photo }: { photo: Case["photo"] }) {
  const comparison = photo.comparison ?? "unavailable";
  return (
    <div className="photo-summary">
      <strong className={comparison === "similar" ? "success" : "warn"}>
        {comparisonLabels[comparison]}
      </strong>
      <p>{photo.detail}</p>
      {photo.similarity != null && (
        <small>
          Catalog similarity {photo.similarity.toFixed(2)} · {photo.compared}{" "}
          {photo.compared === 1 ? "view" : "views"} checked
        </small>
      )}
      {photo.class_margin != null && (
        <small>
          Classifier margin {photo.class_margin.toFixed(2)} · Gaps below 0.20
          between the top two labels require review.
        </small>
      )}
      {photo.score != null && (
        <small>
          Prompt score {photo.score.toFixed(2)}
          {photo.prompt_signal && " for “" + photo.prompt_signal + "”"}. This
          measures the leading text description. It cannot confirm damage or a
          SKU match.
        </small>
      )}
    </div>
  );
}

export function Investigation({
  item,
}: {
  item: Pick<Case, "finding" | "photo">;
}) {
  const checks = item.finding.checks;
  const passed = checks.filter((c) => c.passed).length;
  return (
    <section className="panel checks">
      <div className="line">
        <h3>
          <ScanSearch />
          Investigation
        </h3>
        <small>
          {passed} of {checks.length} checks passed
        </small>
      </div>
      {checks.map((check) => (
        <details key={check.title}>
          <summary>
            {check.passed ? (
              <span className="check">
                <Check />
              </span>
            ) : (
              <TriangleAlert className="warn" />
            )}
            <strong>{check.title}</strong>
            {check.passed && (
              <small className="check-value">{check.summary}</small>
            )}
            <ChevronRight className="arrow" />
          </summary>
          <div className="source">
            <p>{check.detail}</p>
            {check.source === "Photo evidence" &&
              !item.photo.signal &&
              item.photo.score != null && (
                <p>
                  CLIP damage score {(item.photo.score * 100).toFixed(1)}%
                  relative to three candidate descriptions. This score does not
                  establish the cause.
                </p>
              )}
            <strong>{check.source}</strong>
            <p>{check.evidence}</p>
          </div>
        </details>
      ))}
    </section>
  );
}

export function Timeline({ item }: { item: Case }) {
  return (
    <section className="panel">
      <h3>
        <History />
        Case history
      </h3>
      <ol className="events">
        {item.events.toReversed().map((event, index) => (
          <li key={index}>
            <strong>{event.title}</strong>
            <p>{event.detail}</p>
            <small>{formattedDate(event.at)}</small>
          </li>
        ))}
      </ol>
      {item.sample && (
        <small>Sample case with fictional customer details.</small>
      )}
    </section>
  );
}
