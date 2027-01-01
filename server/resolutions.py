"""Decisions on covered claims where only the original part is unavailable."""

from datetime import datetime

from . import sourcing, store
from .catalog import CATALOG
from .database import Connection, begin_write
from .investigation import investigate
from .models import Claim, Option, Photo, PlanAction
from .safety_service import has_case_safety
from .store import Conflict


def describe(option: Option) -> str:
    return f"{option.name} · {option.sku} · ₹{option.cost:,} · {option.policy}"


def check_action(record: dict, action: PlanAction) -> None:
    if record["version"] != action.version:
        raise Conflict("This case has changed. Refresh before continuing.")

    status = record["status"]
    prior = record["finding"]
    pending = status == "Manager review"
    if action.action == "propose" and record.get("contact", {}).get("pending"):
        raise Conflict("Review the new customer message before proposing a replacement.")
    if action.action in {"propose", "source", "approve", "refresh"} and has_case_safety(record):
        raise Conflict("A safety concern blocks replacement plans, sourcing and approval.")
    planning = status == "Escalated" and bool(prior.get("options"))
    if action.action == "refresh":
        # Older stock referrals predate the options field. Never reopen a
        # manual escalation or let a stock refresh bypass an evidence request.
        older = (
            status == "Escalated"
            and "options" not in prior
            and prior["reasons"] == ["The compatible part is out of stock."]
        )
        if not (planning or older or status in {"Sourcing", "In review"}):
            raise Conflict("This case is not awaiting a stock check.")
    elif action.action in {"approve", "decline", "withdraw"}:
        if not pending:
            raise Conflict("There is no pending proposal for this case.")
    elif not planning:
        raise Conflict("Only a covered claim with a stock shortage can use this option.")

    if action.action != "refresh" and not action.note:
        raise Conflict("Add a reason for this decision.")
    if (action.action == "propose") != bool(action.sku):
        raise Conflict("Choose a replacement only when submitting a proposal.")


def decide(db: Connection, case_id: int, action: PlanAction, *, at: datetime | None = None) -> dict:
    record = store.get_case(db, case_id)
    check_action(record, action)
    status, prior = record["status"], record["finding"]
    claim = Claim(**{key: record[key] for key in Claim.model_fields})
    invoice = store.stored_invoice(db, case_id, record)
    reported = datetime.fromisoformat(record["created"]).date()
    begin_write(db)
    if store.get_case(db, case_id)["version"] != action.version:
        raise Conflict("Another reviewer changed this case. Refresh before continuing.")

    # Use the original evidence, the original report date and today's stock.
    # No external calls while holding the lock.
    finding = investigate(
        claim,
        invoice,
        Photo(**record["photo"]),
        reported,
        store.inventory(db),
        local_only=True,
        record_times=True,
    )
    if finding.part != prior["part"] or claim.product not in CATALOG:
        raise Conflict("The original part could not be verified. Refer for specialist review.")

    customer = claim.customer.split()[0]
    product = CATALOG[claim.product]
    detail = action.note
    at = at or store.now()
    reply = finding.reply
    next_status = store.STATUS[finding.outcome]
    if action.action == "refresh":
        if status == "In review" and finding.outcome == "replace":
            raise Conflict("The original part is still available. Refresh the workspace.")
        title = "Stock rechecked"
        if status == "Sourcing":
            supply = sourcing.active_request(case_id, record)
            if finding.options:
                next_status = "Sourcing"
                reply = record["reply"]
            else:
                supply.update(state="Rechecked", follow_up_at=None)
        detail = f"{finding.part} · {status} → {next_status}. {finding.checks[-1].detail}"
    elif action.action == "source":
        if not any(o.kind == "source" for o in finding.options):
            raise Conflict("Sourcing is no longer appropriate. Recheck stock.")
        store.check_order(db, case_id, record, finding.part)
        supply = sourcing.request(case_id, record, at)
        record["supply"] = supply
        next_status, title = "Sourcing", "Sourcing requested"
        detail = f"{supply['reference']} · {supply['supplier']} · {finding.part} · {action.note}"
        reply = (
            f"Hi {customer}, we’re checking availability of the original part for order "
            f"{claim.order}. We’ll update you once we have a confirmed date."
        )
    elif action.action == "propose":
        choice = next((o for o in finding.options if o.sku == action.sku), None)
        if not choice or choice.kind == "source" or choice.model_dump() not in prior["options"]:
            raise Conflict("This replacement is not available for this claim. Recheck stock.")
        next_status, title = "Manager review", "Manager approval requested"
        detail = f"{describe(choice)}. {action.note}"
        record["proposal"] = {"option": choice.model_dump(), "note": action.note}
        reply = (
            f"Hi {customer}, our team is reviewing a replacement option for order "
            f"{claim.order}. We’ll confirm the next step with you."
        )
    else:
        choice = Option(**record.pop("proposal")["option"])
        detail = f"{describe(choice)}. {action.note}"
        if action.action == "approve":
            if choice not in finding.options or choice.kind == "source":
                raise Conflict(
                    "Availability or terms changed. Return this proposal for a new plan."
                )
            store.reserve(db, case_id, record, choice.sku)
            next_status, title = "Approved", "Manager approved replacement"
            detail = f"Reserved 1 × {detail}"
            record["fulfillment"] = choice.model_dump()
            replacement = (
                "a replacement " + product.name
                if choice.kind == "exchange"
                else f"a compatible {choice.name.lower()}"
            )
            reply = (
                f"Hi {customer}, we’ve approved {replacement} at no charge for order "
                f"{claim.order}. Please confirm your delivery address."
            )
        else:
            title = (
                "Manager declined proposal" if action.action == "decline" else "Proposal withdrawn"
            )

    if finding.issue == "Damage" and reply != finding.reply and action.action != "refresh":
        reply += " Please avoid using the item until the issue is resolved."
    record.update(
        status=next_status,
        version=action.version + 1,
        finding=finding.model_dump(),
        invoice=invoice.model_dump(mode="json"),
        checks_version=store.CHECKS_VERSION,
        reply=reply,
    )
    record["events"].append(store.event(title, detail, at))
    return store.save_case(db, case_id, record)
