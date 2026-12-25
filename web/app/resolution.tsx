import { useState } from "react";
import Image from "next/image";
import {
  ArrowUpRight,
  Box,
  Check,
  CheckCircle2,
  Camera,
  ClipboardCheck,
  Mail,
  MessageCircleMore,
  PencilLine,
  Sparkles,
  TrendingDown,
} from "lucide-react";
import {
  money,
  productFor,
  type Action,
  type Case,
  type Review,
  type Workspace,
} from "./data";
import { CopyButton, Dialog } from "./shared";
import { PlanPanel } from "./plan";

function Wave() {
  return (
    <svg
      className="wave"
      viewBox="0 0 200 100"
      fill="none"
      stroke="currentColor"
      strokeWidth=".8"
      aria-hidden="true"
    >
      {Array.from({ length: 19 }, (_, i) => (
        <path
          key={i}
          d={`M 0 ${i * 3 + 14} C 90 ${145 - i * 2}, 122 ${-55 + i * 6}, 211 ${i * 4 - 8}`}
        />
      ))}
    </svg>
  );
}

const labels: Record<Action, string> = {
  approve: "Approve replacement",
  escalate: "Escalate case",
  request: "Prepare request",
  request_photo: "Request new photo",
  close: "Close case",
  save_reply: "Save reply",
};

function ActionDialog({
  action,
  item,
  submit,
  close,
}: {
  action: Action;
  item: Case;
  submit: Review;
  close: () => void;
}) {
  const [note, setNote] = useState(action === "save_reply" ? item.reply : "");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  async function confirm() {
    setBusy(true);
    setError("");
    try {
      await submit(action, note);
      close();
    } catch (err) {
      setError((err as Error).message);
      setBusy(false);
    }
  }
  const request = action === "request" || action === "request_photo";
  return (
    <Dialog
      title={action === "save_reply" ? "Edit customer reply" : labels[action]}
      close={() => {
        if (!busy) close();
      }}
    >
      {action === "approve" ? (
        <p>
          Reserve one <strong>{item.finding.part}</strong> for {item.order}?
          This records the approval and reduces stock by one. Shipping and
          customer contact are handled separately.
        </p>
      ) : request ? (
        <>
          <p>
            {action === "request_photo"
              ? item.finding.photo_request
              : item.reply}
          </p>
          <p className="helper">
            {action === "request_photo" && "This replaces the current draft. "}
            Mark this case as waiting for information. You can copy the reply
            into your support channel. No message will be sent.
          </p>
        </>
      ) : (
        <label>
          {action === "save_reply"
            ? "Draft reply"
            : action === "close"
              ? "Resolution notes"
              : "Reason for escalation"}
          <textarea
            rows={6}
            maxLength={2000}
            value={note}
            onChange={(e) => setNote(e.target.value)}
          />
        </label>
      )}
      {error && <p role="alert">{error}</p>}
      <div className="actions">
        <button className="secondary" disabled={busy} onClick={close}>
          Cancel
        </button>
        <button
          className="primary"
          disabled={busy || (!note.trim() && action !== "approve" && !request)}
          onClick={confirm}
        >
          {busy ? "Saving…" : labels[action]}
        </button>
      </div>
    </Dialog>
  );
}

export function Resolution({
  item,
  data,
  submit,
  addPhoto,
  update,
}: {
  item: Case;
  data: Workspace;
  submit: Review;
  addPhoto: () => void;
  update: (changed: Case) => void;
}) {
  const [action, setAction] = useState<Action>();
  const product = productFor(data, item);
  const { status, finding } = item;
  const part = product.parts.find((p) => p.sku === finding.part);
  const available = part ? data.inventory[part.sku] : 0;
  const approved = status === "Approved";
  const eligible = status === "In review";
  const canRequestPhoto =
    status === "Escalated" && finding.photo_request && !item.photo_requested;
  const awaitingPhoto = status === "Waiting" && item.photo_requested;
  const shortage =
    status === "Escalated" &&
    (!!finding.options?.length ||
      (!finding.options &&
        finding.reasons.length === 1 &&
        finding.reasons[0] === "The compatible part is out of stock."));
  const showPlan =
    shortage ||
    (eligible && !available) ||
    status === "Sourcing" ||
    !!item.proposal ||
    !!item.fulfillment;
  const title = {
    Approved: "Replacement approved",
    Sourcing: "Sourcing requested",
    "Manager review": "Manager review",
    "In review": "Replace " + part?.name.toLowerCase(),
    "Needs info": "Request more evidence",
    Waiting: awaitingPhoto ? "Waiting for a new photo" : "Waiting for evidence",
    Escalated: canRequestPhoto
      ? "Check the customer photo"
      : "Specialist review",
    Closed: "Case closed",
  }[status];
  const reviewNote = item.events.findLast(
    (e) => e.title === "Closed after review" || e.title.startsWith("Escalated"),
  );
  return (
    <div className="stack">
      {showPlan && part ? (
        <PlanPanel
          key={item.version}
          item={item}
          part={part}
          unitCost={product.replacement_cost}
          data={data}
          update={update}
          closeCase={() => setAction("close")}
        />
      ) : (
        <section className="panel resolution">
          <Wave />
          <h3>
            <Sparkles />
            {approved || status === "Closed" ? "Resolution" : "Recommendation"}
          </h3>
          <h2>{title}</h2>
          {approved || eligible ? (
            <p>
              {approved
                ? "One part has been reserved for this order."
                : "Covered by warranty. A single part can be replaced without a full product return."}
            </p>
          ) : awaitingPhoto ? (
            <p>
              When the customer responds, add a different photo. The original
              invoice and reporting date stay on this case.
            </p>
          ) : (
            <p>{reviewNote?.detail || finding.reasons.join(" ")}</p>
          )}
          {part && status !== "Closed" && (
            <div className="part">
              {part.sku === "AAR-FL-01" ? (
                <Image
                  className="thumb"
                  src="/products/leg.webp"
                  alt="Replacement leg"
                  width={48}
                  height={48}
                />
              ) : (
                <span className="part-icon">
                  <Box />
                </span>
              )}
              <div>
                <strong>{part.name}</strong>
                <small>{part.sku}</small>
              </div>
              <span className={available ? "stock" : "warn"}>
                {available ? available + " in stock" : "Out of stock"}
              </span>
            </div>
          )}
          {part && (approved || eligible) && (
            <div className="costs">
              <div className="line">
                Full replacement<span>{money(product.replacement_cost)}</span>
              </div>
              <div className="line">
                Part replacement<span>{money(part.cost)}</span>
              </div>
              <div className="line saving">
                <span>
                  <TrendingDown />
                  Estimated savings
                </span>
                <strong>{money(product.replacement_cost - part.cost)}</strong>
              </div>
            </div>
          )}
          {eligible && (
            <button
              className="primary wide"
              disabled={!available}
              onClick={() => setAction("approve")}
            >
              <Check />
              Approve replacement
            </button>
          )}
          {status === "Needs info" && (
            <button
              className="primary wide"
              onClick={() => setAction("request")}
            >
              <MessageCircleMore />
              Prepare request
            </button>
          )}
          {canRequestPhoto && (
            <button
              className="primary wide"
              onClick={() => setAction("request_photo")}
            >
              <Camera /> Request new photo
            </button>
          )}
          {awaitingPhoto && (
            <button className="primary wide" onClick={addPhoto}>
              <Camera /> Add new photo
            </button>
          )}
          {(eligible || status === "Needs info" || status === "Waiting") && (
            <button
              className="secondary wide"
              onClick={() => setAction("escalate")}
            >
              <ArrowUpRight />
              Escalate
            </button>
          )}
          {status === "Escalated" && (
            <button
              className="secondary wide"
              onClick={() => setAction("close")}
            >
              <ClipboardCheck />
              Close after review
            </button>
          )}
          {approved && (
            <div className="success stamp">
              <CheckCircle2 />
              Stock reserved
            </div>
          )}
        </section>
      )}
      {eligible && !available ? (
        <section className="panel reply">
          <h3>
            <Mail /> Customer reply
          </h3>
          <p>Stock changed. Recheck the case before offering a replacement.</p>
        </section>
      ) : (
        <section className="panel reply">
          <div className="line">
            <h3>
              <Mail />
              Customer reply
            </h3>
            <div className="tools">
              <button
                className="icon"
                aria-label="Edit reply"
                title="Edit reply"
                onClick={() => setAction("save_reply")}
              >
                <PencilLine />
              </button>
              <CopyButton text={item.reply} />
            </div>
          </div>
          <p>{item.reply}</p>
          <small>
            Draft only ·{" "}
            {item.events.at(-1)?.title === "Reply edited"
              ? "Edited by reviewer"
              : awaitingPhoto
                ? "Photo request"
                : item.finding.writer}
          </small>
        </section>
      )}
      {action && (
        <ActionDialog
          action={action}
          item={item}
          submit={submit}
          close={() => setAction(undefined)}
        />
      )}
    </div>
  );
}
