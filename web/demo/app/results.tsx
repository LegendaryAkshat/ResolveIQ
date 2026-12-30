import Image from "next/image";
import { money } from "../../app/data";
import { type Catalog, type Run, signals } from "./decision";
import { PhotoReview } from "./photo-review";

export function Results({
  run,
  catalog,
  preview,
  firstPhoto,
}: {
  run: Run;
  catalog: Catalog;
  preview: string[];
  firstPhoto?: File;
}) {
  const { finding, priority, hours, steps, product, invoice, seconds, photos } =
    run;
  const part = product.parts.find((p) => p.sku === finding.part);
  const coverage = steps.find((step) => step.stage === "Coverage");
  const policy = catalog.policies.find((item) =>
    coverage?.refs.includes(item.ref),
  );
  const options = finding.options ?? [];
  const best = options[0];
  const title =
    finding.outcome === "replace"
      ? "Recommend a part replacement"
      : finding.outcome === "request"
        ? "Request evidence"
        : best?.kind === "substitute"
          ? "Request manager approval"
          : best?.kind === "source"
            ? "Source the original part"
            : "Specialist review";
  const cost = finding.outcome === "replace" ? part?.cost : best?.cost;
  const policies = new Set([
    ...steps.flatMap((step) => step.refs),
    ...options.map((o) => o.policy),
  ]);
  return (
    <>
      <section
        className="panel tour-verdict"
        aria-live="polite"
        data-outcome={finding.outcome}
      >
        <div className="line">
          <small>RECOMMENDATION</small>
          <small>{seconds.toFixed(1)} s on device</small>
        </div>
        <h2>{title}</h2>
        <p>
          {finding.reasons.length
            ? finding.reasons.join(" ")
            : finding.title + " · " + finding.part + " is available."}
        </p>
        <strong>
          {priority} priority · {hours}h decision target
        </strong>
        <p>{run.next}</p>
        {cost !== undefined && (
          <div className="tour-cost">
            <div>
              <small>Whole item</small>
              <strong>{money(product.replacement_cost)}</strong>
            </div>
            <div>
              <small>
                {best?.kind === "substitute" ? "Substitute" : "Part"}
              </small>
              <strong>{money(cost)}</strong>
            </div>
            <div>
              <small>Difference</small>
              <strong>{money(product.replacement_cost - cost)}</strong>
            </div>
          </div>
        )}
        {options.map((o) => (
          <div key={o.kind + o.sku}>
            <strong>
              {o.kind === "source"
                ? "Source original"
                : o.kind === "exchange"
                  ? "Exchange exception"
                  : "Compatible part"}{" "}
              · {o.sku} · {money(o.cost)}
            </strong>
            <p>{o.reason}</p>
            <small>
              {o.kind === "source"
                ? "Supplier confirmation needed"
                : "Manager approval required"}{" "}
              · {o.policy}
            </small>
          </div>
        ))}
        <small>
          {cost !== undefined && "Item costs exclude shipping and labor. "}A
          person must review the decision. No order or reservation was created.
        </small>
      </section>
      <section className="panel tour-claim live-evidence">
        <h3>Photo analysis</h3>
        {!photos.length && <p>No product photo supplied.</p>}
        {photos.map((photo, i) => (
          <div key={preview[i]}>
            <div className="tour-photos">
              <figure>
                {product.image ? (
                  <Image
                    unoptimized
                    src={"/ResolveIQ/" + product.image + ".webp"}
                    alt={product.name}
                    width={340}
                    height={230}
                  />
                ) : (
                  <span>No catalog photo</span>
                )}
                <figcaption>Catalog · {product.sku}</figcaption>
              </figure>
              <figure>
                <Image
                  unoptimized
                  src={preview[i]}
                  alt="Claim evidence"
                  width={340}
                  height={230}
                />
                <figcaption>Claim photo {i + 1}</figcaption>
              </figure>
            </div>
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
              <dd>
                {photo.similarity === null
                  ? "Unavailable"
                  : (photo.similarity * 100).toFixed(1) + "%"}
              </dd>
              <dt>CLIP prompt</dt>
              <dd>{signals[photo.prompt]}</dd>
              {photo.review ? (
                <>
                  <dt>Review needed</dt>
                  <dd>{photo.review}</dd>
                </>
              ) : (
                <>
                  <dt>Classifier margin</dt>
                  <dd>{photo.margin?.toFixed(2) ?? "Unavailable"}</dd>
                </>
              )}
            </dl>
            {!photo.mismatch && !photo.damage && (
              <p className="invoice-review">
                {photo.review
                  ? photo.review
                  : photo.similarity !== null && photo.similarity < 0.72
                    ? "Below the 72% catalog match threshold. Ask for a wider, well-lit photo showing the whole product and the damaged area."
                    : photo.label === "missing_hardware" ||
                        photo.label === "hardware"
                      ? "Check the visible hardware against the assembly guide parts list before approving a missing-part claim."
                      : photo.label !== photo.prompt
                        ? "The image classifier and text prompts disagree. Request a clear side-lit close-up from another angle."
                        : "Visual confidence is below the approval threshold. Ask for a sharper photo from a different angle."}
              </p>
            )}
          </div>
        ))}
        {!!photos.length && (
          <small>
            Similarity measures resemblance to the catalog. The margin is the
            gap between the top two defect scores.
          </small>
        )}
        <h3>Invoice · {invoice.method}</h3>
        <dl>
          <dt>Order ID</dt>
          <dd>{invoice.order || "Unverified"}</dd>
          <dt>Product SKU</dt>
          <dd>{invoice.product || "Unverified"}</dd>
          <dt>Purchase date</dt>
          <dd>{invoice.purchased || "Unverified"}</dd>
        </dl>
        {invoice.method !== "No invoice" &&
          (!invoice.order || !invoice.product || !invoice.purchased) && (
            <p className="invoice-review">
              Check the unverified fields against the original. An invoice
              number alone cannot confirm the order or product.
            </p>
          )}
        {invoice.item_note && <p>{invoice.item_note}</p>}
        {invoice.items?.map((item, i) => (
          <p key={i}>
            {item.model_number} · {item.description}
          </p>
        ))}
        <h3>Investigation checks</h3>
        {part && (
          <p>
            {part.name} · {part.sku} · {run.units} in stock. {part.step}
          </p>
        )}
        {steps.map((step, i) => {
          const check = finding.checks[i];
          return (
            <details key={step.stage} open={!!check && !check.passed}>
              <summary>
                {step.stage} · {step.confidence} confidence
              </summary>
              {check && <p>{check.detail}</p>}
              <p>{step.basis}</p>
            </details>
          );
        })}
        <h3>Warranty references</h3>
        {catalog.policies
          .filter((p) => policies.has(p.ref))
          .map((p) => (
            <details key={p.ref}>
              <summary>
                {p.ref} · {p.title}
              </summary>
              <p>{p.text}</p>
            </details>
          ))}
        {!product.parts.length && (
          <p>The merchant must confirm its own warranty and stock.</p>
        )}
      </section>
      {firstPhoto &&
        photos[0] &&
        !photos.some((photo) => photo.mismatch) &&
        part &&
        policy &&
        finding.issue === "Damage" && (
          <PhotoReview
            key={preview[0]}
            file={firstPhoto}
            part={part}
            policy={policy}
          />
        )}
      <section className="panel tour-draft">
        <h3>Customer update</h3>
        <small>Draft only · Nothing sent</small>
        <p>{finding.reply}</p>
        {finding.photo_request && (
          <>
            <h3>Optional photo follow-up</h3>
            <p>{finding.photo_request}</p>
          </>
        )}
      </section>
    </>
  );
}
