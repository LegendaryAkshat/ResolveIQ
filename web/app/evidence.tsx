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
import {
  casePhoto,
  formattedDate,
  productImage,
  type Case,
  type Product,
} from "./data";
import { InvoiceItems } from "./invoice-items";
import { Dialog } from "./shared";
import { Citations } from "./citations";
import { ReportLink, ReviewFlags, Timings, Views } from "./review";

export function Complaint({
  item,
  product,
  addEvidence,
}: {
  item: Case;
  product: Product;
  addEvidence?: () => void;
}) {
  const [view, setView] = useState("");
  const photo = casePhoto(item);
  const hasHistory = !!item.previous_photos?.length;
  const reference = item.photo.reference || productImage(product);
  const bill = item.invoice;
  return (
    <section className="panel">
      <div className="line case-report">
        <h3>
          <MessageSquareText />
          Customer complaint
        </h3>
        <ReportLink
          href={"/api/cases/" + item.id + "/report?version=" + item.version}
        />
      </div>
      <p className="quote">{item.complaint}</p>
      {hasHistory ? (
        <>
          <PhotoHistory key={item.id} item={item} />
          <div className="line helper examples">
            {reference && (
              <button className="link" onClick={() => setView(product.name)}>
                View catalog photo
              </button>
            )}
            {item.document && (
              <button className="link" onClick={() => setView("Invoice")}>
                View invoice
              </button>
            )}
          </div>
        </>
      ) : (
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
      )}
      <div className="product-line">
        <span>{product.name}</span>
        <b>·</b>
        {product.sku}
      </div>
      <Views key={item.version} photo={item.photo} src={photo} />
      {!hasHistory && item.photo.signal && !item.photo.views?.length && (
        <PhotoSummary photo={item.photo} />
      )}
      {addEvidence &&
        !item.photo_requested &&
        (item.status === "Needs info" || item.status === "Waiting") && (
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

function PhotoHistory({ item }: { item: Case }) {
  const history = item.previous_photos ?? [];
  const [version, setVersion] = useState<number>();
  const [view, setView] = useState<"previous" | "current">();
  const previous = history.find((p) => p.version === version) ?? history.at(-1);
  if (!previous) return null;
  const photos = {
    previous: {
      name: previous === history[0] ? "Original photo" : "Previous photo",
      src: `/api/cases/${item.id}/photos/${previous.version}`,
      photo: previous.photo,
    },
    current: { name: "Current photo", src: casePhoto(item), photo: item.photo },
  };
  return (
    <div className="photo-history">
      {history.length > 1 && (
        <label>
          Compare current photo with
          <select
            value={previous.version}
            onChange={(e) => setVersion(Number(e.target.value))}
          >
            {history.map((p, i) => (
              <option key={p.version} value={p.version}>
                Photo {i + 1} · replaced {formattedDate(p.replaced_at)}
              </option>
            ))}
          </select>
        </label>
      )}
      <div className="photo-pair">
        {(["previous", "current"] as const).map((key) => {
          const { name, src, photo } = photos[key];
          const comparison = photo.comparison ?? "unavailable";
          return (
            <button
              className="photo-card"
              key={key}
              onClick={() => setView(key)}
            >
              <Image src={src} alt="" width={240} height={154} />
              <strong>{name}</strong>
              <small className={comparison === "similar" ? "success" : "warn"}>
                {comparisonLabels[comparison]}
              </small>
            </button>
          );
        })}
      </div>
      <Views
        key={previous.version}
        photo={previous.photo}
        src={photos.previous.src}
      />
      {view && (
        <Dialog title={photos[view].name} close={() => setView(undefined)}>
          <Image
            className="preview"
            src={photos[view].src}
            alt={photos[view].name}
            width={550}
            height={550}
          />
          <PhotoSummary photo={photos[view].photo} />
          {view === "previous" && (
            <small>
              Replaced {formattedDate(previous.replaced_at)} ·{" "}
              {
                {
                  refer: "Escalated",
                  request: "More evidence needed",
                  replace: "Replacement recommended",
                }[previous.outcome]
              }
            </small>
          )}
        </Dialog>
      )}
    </div>
  );
}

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
  flags,
}: {
  item: Pick<Case, "finding" | "photo">;
  flags?: string[];
}) {
  const checks = item.finding.checks;
  const report = item.finding.report;
  const decision = report?.steps.at(-1);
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
      <ReviewFlags flags={flags} />
      {report && decision && (
        <div
          className="finding-note"
          data-conflict={report.conflicts.length > 0}
        >
          <strong>
            {report.conflicts.length
              ? "Conflicting evidence"
              : "Investigation summary"}
          </strong>
          {report.conflicts.length ? (
            <ul>
              {report.conflicts.map((message) => (
                <li key={message}>{message}</li>
              ))}
            </ul>
          ) : (
            <p>{report.summary}</p>
          )}
          <Citations sources={report.sources} refs={decision.refs} />
        </div>
      )}
      <ol className="trace" aria-label="Investigation timeline">
        {checks.map((check, index) => {
          const step = report?.steps[index];
          return (
            <li key={check.title}>
              <details>
                <summary>
                  {check.passed ? (
                    <span className="check">
                      <Check />
                    </span>
                  ) : (
                    <TriangleAlert className="warn" />
                  )}
                  <div className="stage-title">
                    <strong>{check.title}</strong>
                    {step && (
                      <small>
                        {step.stage} ·{" "}
                        {step.confidence === "Unrated"
                          ? "Unrated"
                          : step.confidence + " confidence"}
                      </small>
                    )}
                  </div>
                  {check.passed && (
                    <small className="check-value">{check.summary}</small>
                  )}
                  <ChevronRight className="arrow" />
                </summary>
                <div className="source">
                  <p>{check.detail}</p>
                  {step && <p className="basis">{step.basis}</p>}
                  {check.source === "Photo evidence" &&
                    !item.photo.signal &&
                    item.photo.score != null && (
                      <p>
                        CLIP damage score {(item.photo.score * 100).toFixed(1)}%
                        relative to three candidate descriptions. This score
                        does not establish the cause.
                      </p>
                    )}
                  <strong>{check.source}</strong>
                  <p>{check.evidence}</p>
                  {report && step && (
                    <Citations sources={report.sources} refs={step.refs} />
                  )}
                </div>
              </details>
            </li>
          );
        })}
        {decision && report && (
          <li className="trace-end">
            <span className="end-point">
              <ScanSearch />
            </span>
            <div>
              <strong>Decision · {decision.confidence} confidence</strong>
              <p>{decision.basis}</p>
              <small>
                {report.method} · {report.sources.length} sources
              </small>
            </div>
          </li>
        )}
      </ol>
      {report && <Timings report={report} />}
      {report && (
        <small className="rubric">
          Confidence is a rule-based rating of the evidence behind each check.
        </small>
      )}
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
            <small>
              {formattedDate(event.at)}
              {event.actor && " · " + event.actor}
            </small>
          </li>
        ))}
      </ol>
      {item.sample && (
        <small>Sample case with fictional customer details.</small>
      )}
    </section>
  );
}
