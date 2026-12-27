import { useState, type FormEvent } from "react";
import {
  CheckCircle2,
  ChevronRight,
  ClipboardCheck,
  LoaderCircle,
  PackageCheck,
  RefreshCw,
  ShieldCheck,
  TrendingDown,
} from "lucide-react";
import {
  api,
  money,
  type Case,
  type Part,
  type PlanOption,
  type Workspace,
} from "./data";
import { Dialog } from "./shared";
import { SupplierTracker } from "./supplier";

const labels = {
  propose: "Request manager approval",
  source: "Start sourcing",
  approve: "Approve and reserve",
  decline: "Return for revision",
  withdraw: "Withdraw request",
};
type Decision = keyof typeof labels;

const optionTitles = {
  substitute: "Compatible part",
  source: "Source original",
  exchange: "Whole product",
};

export function OptionCard({
  option,
  units,
  recommended,
}: {
  option: PlanOption;
  units?: number;
  recommended?: boolean;
}) {
  return (
    <div className="plan-option">
      <div className="line">
        <strong>{optionTitles[option.kind]}</strong>
        <strong>{money(option.cost)}</strong>
      </div>
      <span>
        {option.name} · {option.sku}
      </span>
      <p>{option.reason}</p>
      <div className="option-meta">
        {recommended && <span className="preferred">Recommended</span>}
        {option.kind !== "source" && units != null && (
          <span className={units ? "success" : "warn"}>
            {units ? units + " in stock" : "Unavailable"}
          </span>
        )}
        <span>
          {option.policy} · {option.kind === "source" ? "Reviewer" : "Manager"}
        </span>
      </div>
    </div>
  );
}

function DecisionDialog({
  decision,
  option,
  item,
  close,
  update,
}: {
  decision: Decision;
  option: PlanOption;
  item: Case;
  close: () => void;
  update: (changed: Case) => void;
}) {
  const [note, setNote] = useState("");
  const [code, setCode] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const manager = decision === "approve" || decision === "decline";
  const instructions = {
    propose:
      option.kind === "exchange"
        ? "Explain why the customer cannot wait for the original part."
        : "Explain why this substitute is suitable. No stock is held until approval.",
    source:
      "Record the sourcing request here. Contact the supplier separately. No stock or delivery date is promised.",
    withdraw:
      "Cancel this request and check the available options again. No stock will be reserved.",
    approve:
      "Confirm fit, cost and availability. Approval reserves one unit and updates the reply. No shipment or message will be sent.",
    decline:
      "Explain what the reviewer should change. The claim stays open and no stock will be reserved.",
  };
  async function submit(event: FormEvent) {
    event.preventDefault();
    if (busy) return;
    setBusy(true);
    setError("");
    try {
      const changed = await api<Case>(`cases/${item.id}/plan`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          ...(manager ? { "X-Manager-Code": code.trim() } : {}),
        },
        body: JSON.stringify({
          action: decision,
          version: item.version,
          note,
          sku: decision === "propose" ? option.sku : undefined,
        }),
      });
      update(changed);
      close();
    } catch (err) {
      setCode("");
      setError((err as Error).message);
      setBusy(false);
    }
  }
  return (
    <Dialog
      title={labels[decision]}
      close={() => {
        if (!busy) close();
      }}
    >
      <form onSubmit={submit}>
        <OptionCard option={option} />
        <p>{instructions[decision]}</p>
        {manager && item.proposal && (
          <p className="plan-note">
            <strong>Reviewer’s reason</strong>
            {item.proposal.note}
          </p>
        )}
        <label>
          {manager ? "Manager decision note" : "Reason for request"}
          <textarea
            required
            rows={3}
            maxLength={1000}
            value={note}
            onChange={(e) => setNote(e.target.value)}
          />
        </label>
        {manager && (
          <label>
            Manager code
            <input
              type="password"
              autoComplete="off"
              required
              value={code}
              onChange={(e) => setCode(e.target.value)}
            />
          </label>
        )}
        {error && <p role="alert">{error}</p>}
        <button
          className="primary wide"
          disabled={busy || !note.trim() || (manager && !code.trim())}
        >
          {busy && <LoaderCircle className="spin" />}
          {labels[decision]}
        </button>
      </form>
    </Dialog>
  );
}

export function PlanPanel({
  item,
  part,
  unitCost,
  data,
  update,
  closeCase,
}: {
  item: Case;
  part: Part;
  unitCost: number;
  data: Workspace;
  update: (changed: Case) => void;
  closeCase: () => void;
}) {
  const [selection, setSelection] = useState("");
  const [decision, setDecision] = useState<Decision>();
  const [error, setError] = useState("");
  const [checking, setChecking] = useState(false);
  const options = item.finding.options ?? [];
  const sourcing = item.status === "Sourcing";
  const pending = item.proposal;
  const approved = item.fulfillment;
  const selected =
    approved ??
    pending?.option ??
    options.find((o) => o.sku === selection) ??
    options[0];
  const returned = item.events.findLast(
    (e) => e.title === "Manager declined proposal",
  );
  const changed =
    !approved &&
    (data.inventory[part.sku] > 0 ||
      (selected &&
        selected.kind !== "source" &&
        !data.inventory[selected.sku]) ||
      (selected?.kind === "exchange" &&
        data.substitutes.some(
          (alt) => alt.original === part.sku && data.inventory[alt.sku] > 0,
        )));
  const title = approved
    ? "Replacement approved"
    : pending
      ? "Review proposed replacement"
      : sourcing
        ? "Sourcing the original part"
        : "Compare replacements";

  async function refresh() {
    setChecking(true);
    setError("");
    try {
      update(
        await api<Case>(`cases/${item.id}/plan`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ action: "refresh", version: item.version }),
        }),
      );
    } catch (err) {
      setError((err as Error).message);
      setChecking(false);
    }
  }
  return (
    <section className="panel resolution plan">
      <h3>
        <PackageCheck /> Resolution plan
      </h3>
      <h2>{title}</h2>
      <p>
        {part.name} · {part.sku} ·{" "}
        {approved
          ? "Original unavailable at approval"
          : data.inventory[part.sku]
            ? "Back in stock"
            : "Out of stock"}
      </p>
      {!options.length && !approved && !pending && (
        <p className="plan-note">
          Recheck the original evidence and current stock to see available
          options.
        </p>
      )}
      {sourcing ? (
        <SupplierTracker item={item} data={data} update={update} />
      ) : pending || approved ? (
        <OptionCard
          option={selected}
          units={approved ? undefined : data.inventory[selected.sku]}
        />
      ) : (
        <>
          {returned && (
            <p className="plan-note">
              <strong>Returned by manager</strong>
              {returned.detail}
            </p>
          )}
          {options.map((option, i) => (
            <label className="plan-choice" key={option.sku}>
              <input
                type="radio"
                name="plan"
                checked={option.sku === selected.sku}
                onChange={() => setSelection(option.sku)}
              />
              <OptionCard
                option={option}
                units={data.inventory[option.sku]}
                recommended={i === 0}
              />
            </label>
          ))}
        </>
      )}
      {selected && !sourcing && (
        <div className="costs">
          <div className="line">
            Full replacement<span>{money(unitCost)}</span>
          </div>
          <div className="line saving">
            <span>
              <TrendingDown />
              Estimated savings
            </span>
            <strong>{money(selected.savings)}</strong>
          </div>
        </div>
      )}
      {pending && (
        <p className="plan-note">
          <strong>Reviewer’s reason</strong>
          {pending.note}
        </p>
      )}
      {changed && !sourcing && (
        <p className="warn">
          Stock has changed.{" "}
          {pending
            ? "Return or withdraw the proposal to refresh the plan."
            : "Recheck stock before proceeding."}
        </p>
      )}
      {approved ? (
        <div className="success stamp">
          <CheckCircle2 />
          Reserved 1 × {approved.sku}
        </div>
      ) : pending ? (
        <>
          {!data.manager_enabled && (
            <p className="warn">
              Manager decisions are disabled. Configure RESOLVEIQ_MANAGER_CODE
              on the local server.
            </p>
          )}
          <button
            className="primary wide"
            disabled={
              !data.manager_enabled || changed || !!item.contact?.pending
            }
            onClick={() => setDecision("approve")}
          >
            <ShieldCheck />
            Approve and reserve
          </button>
          <button
            className="secondary wide"
            disabled={!data.manager_enabled}
            onClick={() => setDecision("decline")}
          >
            Return for revision
          </button>
          <button className="link" onClick={() => setDecision("withdraw")}>
            Withdraw request
          </button>
        </>
      ) : (
        <>
          {!sourcing && selected && (
            <button
              className="primary wide"
              disabled={changed || checking || !!item.contact?.pending}
              onClick={() =>
                setDecision(selected.kind === "source" ? "source" : "propose")
              }
            >
              {selected.kind === "source" ? labels.source : labels.propose}
              <ChevronRight />
            </button>
          )}
          <button
            className="secondary wide"
            disabled={checking}
            onClick={refresh}
          >
            <RefreshCw className={checking ? "spin" : ""} />
            Recheck stock
          </button>
          {item.status === "Escalated" && (
            <button
              className="link"
              onClick={closeCase}
              disabled={checking || !!item.contact?.pending}
            >
              <ClipboardCheck />
              Close after review
            </button>
          )}
        </>
      )}
      {error && <p role="alert">{error}</p>}
      {decision && (
        <DecisionDialog
          item={item}
          option={selected}
          decision={decision}
          close={() => setDecision(undefined)}
          update={update}
        />
      )}
    </section>
  );
}
