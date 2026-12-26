import { useState, type FormEvent } from "react";
import { ClipboardList, PackageCheck, Truck } from "lucide-react";
import { api, type Case, type Workspace } from "./data";
import { Dialog, CopyButton } from "./shared";
import { ist } from "./service";

const actions = {
  confirm: "Confirm delivery date",
  delay: "Report delay",
  follow_up: "Log follow-up",
  unavailable: "Supplier cannot supply",
  cancel: "Cancel sourcing",
  receive: "Receive stock",
};
type Update = keyof typeof actions;

export function SupplierTracker({
  item,
  data,
  update,
}: {
  item: Case;
  data: Workspace;
  update: (item: Case) => void;
}) {
  const supply = item.supply;
  const [action, setAction] = useState<Update>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  if (!supply) return <p>Refresh the workspace to load supplier details.</p>;
  const receive = action === "receive";
  const returns = action === "cancel" || action === "unavailable";
  const draft = `Reference ${supply.reference} · Please confirm availability and the expected warehouse delivery date for 1 × ${supply.sku}. Please let us know if this part is no longer available.`;
  function close() {
    if (!busy) {
      setError("");
      setAction(undefined);
    }
  }
  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (busy) return;
    const form = new FormData(e.currentTarget);
    const note = String(form.get("note")).trim();
    if (!note) {
      setError("Enter a note for the case history.");
      return;
    }
    setBusy(true);
    setError("");
    try {
      const result = await api<Case>(`cases/${item.id}/supplier`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          ...(receive
            ? { "X-Manager-Code": String(form.get("code")).trim() }
            : {}),
        },
        body: JSON.stringify({
          action,
          version: item.version,
          note,
          eta: form.get("eta") || undefined,
          ...(receive
            ? {
                reference: form.get("reference"),
                quantity: Number(form.get("quantity")),
              }
            : {}),
        }),
      });
      setAction(undefined);
      update(result);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <div className="supplier-card">
        <div className="line">
          <h3>
            <Truck />
            {supply.supplier}
          </h3>
          <span
            className="supplier-state"
            data-delay={supply.state === "Delayed"}
          >
            {supply.state}
          </span>
        </div>
        <dl>
          <dt>Request</dt>
          <dd>{supply.reference}</dd>
          <dt>Expected at warehouse</dt>
          <dd>{supply.eta ?? "Unconfirmed"}</dd>
          <dt>Follow up by</dt>
          <dd>{supply.follow_up_at && ist(supply.follow_up_at)}</dd>
        </dl>
        {supply.last_note && (
          <p className="supplier-note">{supply.last_note}</p>
        )}
        <details>
          <summary>Supplier request draft</summary>
          <p>{draft}</p>
          <div className="line">
            <small>Copy to your supplier channel. Nothing is sent.</small>
            <CopyButton text={draft} label="Copy supplier request" />
          </div>
        </details>
        <details>
          <summary>Compare replacements</summary>
          {item.finding.options?.map((o) => (
            <p key={o.sku}>
              {o.name} · {o.sku} · ₹{o.cost.toLocaleString("en-IN")}
            </p>
          ))}
          <small>
            Cancel sourcing or record that the supplier cannot supply to return
            to planning.
          </small>
        </details>
      </div>
      {item.events.at(-1)?.title === "Partial delivery" && (
        <p className="plan-note" role="status">
          {item.events.at(-1)?.detail}
        </p>
      )}
      <button className="primary wide" onClick={() => setAction("confirm")}>
        <ClipboardList />
        Update supplier
      </button>
      <button
        className="secondary wide"
        disabled={!data.manager_enabled}
        onClick={() => setAction("receive")}
      >
        <PackageCheck />
        Receive stock
      </button>
      {!data.manager_enabled && (
        <p className="helper">
          A manager code must be configured to receive stock.
        </p>
      )}
      {action && (
        <Dialog
          title={receive ? "Receive stock" : "Update supplier"}
          close={close}
        >
          <form onSubmit={submit}>
            <p>
              <strong>{supply.supplier}</strong> · {supply.reference} ·{" "}
              {supply.sku}
            </p>
            {receive ? (
              <>
                <div className="pair">
                  <label>
                    Delivery reference
                    <input
                      name="reference"
                      required
                      maxLength={40}
                      pattern="[A-Za-z0-9][A-Za-z0-9\/\-]{2,39}"
                      placeholder="GRN-0048"
                    />
                  </label>
                  <label>
                    Units received
                    <input
                      name="quantity"
                      type="number"
                      defaultValue={1}
                      min={1}
                      max={1000}
                      required
                    />
                  </label>
                </div>
                <p className="helper">
                  Only record physical deliveries. This adds stock once per
                  delivery reference and SKU. Urgent cases are rechecked first.
                  Nothing is approved automatically.
                </p>
                <label>
                  Manager code
                  <input
                    name="code"
                    type="password"
                    autoComplete="off"
                    required
                  />
                </label>
              </>
            ) : (
              <>
                <label>
                  Supplier response
                  <select
                    value={action}
                    onChange={(e) => {
                      setAction(e.target.value as Update);
                      setError("");
                    }}
                  >
                    {Object.entries(actions)
                      .filter(([k]) => k !== "receive")
                      .map(([k, name]) => (
                        <option value={k} key={k}>
                          {name}
                        </option>
                      ))}
                  </select>
                </label>
                {(action === "confirm" || action === "delay") && (
                  <label key={action}>
                    Expected delivery (IST){action === "delay" && " · optional"}
                    <input
                      type="date"
                      name="eta"
                      required={action === "confirm"}
                      min={data.operations.today}
                    />
                  </label>
                )}
                <p className="helper">
                  {returns
                    ? "This ends the request and rechecks the original evidence, warranty and stock."
                    : "Record the supplier’s response here. A promised date does not add inventory."}
                </p>
              </>
            )}
            <label>
              Case note
              <textarea rows={3} required maxLength={1000} name="note" />
            </label>
            {error && <p role="alert">{error}</p>}
            <button className="primary wide" disabled={busy}>
              {busy
                ? "Saving…"
                : receive
                  ? "Confirm receipt"
                  : returns
                    ? "Return to planning"
                    : "Save update"}
            </button>
          </form>
        </Dialog>
      )}
    </>
  );
}
