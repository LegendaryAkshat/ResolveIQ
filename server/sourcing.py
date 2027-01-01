"""Manual supplier correspondence and manager-verified deliveries."""

from datetime import datetime, time, timedelta

from . import store
from .database import Connection, begin_write
from .investigation import investigate
from .models import Claim, Photo, StockReceipt, SupplierUpdate
from .operations import IST, triage
from .safety_service import has_case_safety
from .store import Conflict

# One fictional supplier per product line. A request always covers one unit.
SUPPLIERS = {
    "NOL-03": "Loom Upholstery",
    "LYN-02": "Summit Desk Works",
    "VED-05": "Haven Hardware",
    "ELM-04": "Northline Shelving",
    "SOL-07": "Elmwood Tables",
    "AAR-01": "Hearth Seating",
    "RIV-06": "Hearth Seating",
}


def request(case_id: int, record: dict, at: datetime) -> dict:
    return {
        "reference": f"SR-{case_id:04d}-{record['version'] + 1}",
        "supplier": SUPPLIERS[record["product"]],
        "sku": record["finding"]["part"],
        "state": "Awaiting reply",
        "requested_at": at.isoformat(),
        "follow_up_at": (at + timedelta(hours=24)).isoformat(),
        "eta": None,
    }


def active_request(case_id: int, record: dict) -> dict:
    if record["status"] != "Sourcing":
        raise Conflict("This sourcing request is no longer open.")
    if "supply" not in record:
        # Recover requests saved before the supplier tracker was introduced.
        entry = next(
            (e for e in reversed(record["events"]) if e["title"] == "Sourcing requested"), None
        )
        started = entry["at"] if entry else record["created"]
        record["supply"] = request(case_id, record, datetime.fromisoformat(started))
        record["supply"]["reference"] = f"SR-{case_id:04d}-legacy"
    return record["supply"]


def finish(db: Connection, record: dict, state: str) -> None:
    """Re-evaluate the original report. A receipt never authorizes a replacement."""
    claim = Claim(**{key: record[key] for key in Claim.model_fields})
    invoice = store.stored_invoice(db, record["id"], record)
    finding = investigate(
        claim,
        invoice,
        Photo(**record["photo"]),
        datetime.fromisoformat(record["created"]).date(),
        store.inventory(db),
        local_only=True,
        record_times=True,
    )
    if finding.part != record["supply"]["sku"]:
        raise Conflict("The original part needs specialist verification.")
    if has_case_safety(record) and finding.outcome == "replace":
        raise Conflict("A safety concern blocks returning this case for replacement.")
    record["supply"].update(state=state, follow_up_at=None)
    record.update(
        status=store.STATUS[finding.outcome],
        finding=finding.model_dump(),
        reply=finding.reply,
        invoice=invoice.model_dump(mode="json"),
        checks_version=store.CHECKS_VERSION,
    )


def log(db: Connection, record: dict, title: str, detail: str, at: datetime) -> dict:
    case_id = record.pop("id")
    record["version"] += 1
    record["events"].append(store.event(title, detail, at))
    return store.save_case(db, case_id, record)


def receive(db: Connection, case: dict, receipt: StockReceipt, at: datetime) -> dict:
    sku = case["supply"]["sku"]
    reference = receipt.reference.upper()
    inserted = db.execute(
        "INSERT INTO stock_receipts VALUES (?, ?, ?, ?, ?) ON CONFLICT DO NOTHING",
        (reference, sku, receipt.quantity, at.isoformat(), case["id"]),
    )
    if not inserted.rowcount:
        raise Conflict("This delivery has already been recorded for that SKU.")
    if not db.execute(
        "UPDATE inventory SET units=units+? WHERE sku=?", (receipt.quantity, sku)
    ).rowcount:
        raise Conflict("The SKU is missing from inventory.")

    waiting = [
        row
        for row in store.cases(db)
        if row["status"] == "Sourcing"
        and row["finding"]["part"] == sku
        # A safety hold on another order must never roll back a shared delivery.
        and not has_case_safety(row)
    ]

    # A delivery is shared. Route partial shipments by service urgency, even if
    # the receipt was entered on a newer case. Approval still checks live stock.
    def rank(row: dict) -> tuple:
        task = triage(row, at)
        return (
            {"Urgent": 0, "High": 1, "Normal": 2}[task["priority"]],
            task["due"],
            row["created"],
            row["id"],
        )

    waiting.sort(key=rank)
    remaining = receipt.quantity
    detail = f"{reference} · {receipt.quantity} × {sku}. {receipt.note}"
    for row in waiting:
        if not remaining:
            break
        active_request(row["id"], row)
        finish(db, row, "Received")
        if row["status"] == "In review":
            remaining -= 1
        row["supply"]["delivery"] = reference
        log(db, row, "Stock received", f"{detail} Case rechecked → {row['status']}.", at)
    current = store.get_case(db, case["id"])
    if current["status"] == "Sourcing":
        return log(
            db,
            case,
            "Partial delivery",
            f"{detail} Higher priority cases were reviewed first. This request remains open.",
            at,
        )
    return dict(id=case["id"], **current)


def update(
    db: Connection,
    case_id: int,
    action: SupplierUpdate | StockReceipt,
    *,
    at: datetime | None = None,
) -> dict:
    begin_write(db)
    case = dict(id=case_id, **store.get_case(db, case_id))
    if case["version"] != action.version:
        raise Conflict("This request has changed. Refresh before continuing.")
    supply = active_request(case_id, case)
    at = at or store.now()
    if isinstance(action, StockReceipt):
        return receive(db, case, action, at)

    today = at.astimezone(IST).date()
    if action.eta and (action.eta < today or action.eta > today + timedelta(days=365)):
        raise ValueError("Choose a delivery date from today through the next 365 days (IST).")
    if action.action == "confirm" and not action.eta:
        raise ValueError("Enter the expected delivery date.")
    if action.eta and action.action not in {"confirm", "delay"}:
        raise ValueError("Only a confirmation or delay can change the expected date.")
    if (
        action.action == "delay"
        and action.eta
        and supply["eta"]
        and action.eta.isoformat() <= supply["eta"]
    ):
        raise ValueError("Use a later date or leave the revised date unknown.")

    title = {
        "confirm": "Delivery confirmed",
        "delay": "Supplier delayed",
        "follow_up": "Supplier follow-up",
        "unavailable": "Supplier unavailable",
        "cancel": "Sourcing cancelled",
    }[action.action]
    detail = f"{supply['reference']} · {supply['supplier']} · {action.note}"
    if action.action in {"cancel", "unavailable"}:
        finish(db, case, "Cancelled" if action.action == "cancel" else "Unavailable")
    else:
        if action.action in {"confirm", "delay"}:
            supply["state"] = "Confirmed" if action.action == "confirm" else "Delayed"
            supply["eta"] = action.eta.isoformat() if action.eta else None
            detail += f" Expected {supply['eta']} (IST)." if supply["eta"] else " New date unknown."
        due = at + timedelta(hours=12 if supply["state"] == "Delayed" else 24)
        if supply["eta"]:
            end = datetime.combine(
                datetime.fromisoformat(supply["eta"]).date() + timedelta(days=1), time.min, IST
            )
            due = min(due, end)
        supply["follow_up_at"] = due.isoformat()
        intro = f"Hi {case['customer'].split()[0]}, "
        message = "we’re following up on the original part."
        if supply["state"] == "Delayed":
            message = "the supplier has reported a delay with the original part."
        if supply["eta"] and supply["eta"] >= today.isoformat():
            message += f" The supplier estimates arrival at our warehouse on {supply['eta']}."
        case["reply"] = intro + message + " We’ll confirm once the part is available."
        if case["finding"]["issue"] == "Damage":
            case["reply"] += " Please avoid using the item until the issue is resolved."
    supply["last_note"] = action.note
    return log(db, case, title, detail, at)
