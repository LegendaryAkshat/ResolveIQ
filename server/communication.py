"""Customer-facing drafts and records of contact made outside ResolveIQ."""

import re
from datetime import datetime, timedelta

from . import store
from .catalog import CATALOG
from .database import Connection, begin_write
from .models import Acknowledge, CancelReminder, ComposeRequest, ContactMessage, Reminder
from .operations import IST, customer_due
from .safety_service import assess_text_safety, has_case_safety

ContactAction = ContactMessage | Reminder | CancelReminder | Acknowledge
FINISHED = {"Approved", "Closed"}


def load(db: Connection, case_id: int, version: int) -> dict:
    case = store.get_case(db, case_id)
    if case["version"] != version:
        raise store.Conflict("This case changed. Refresh before continuing.")
    return case


def part_name(case: dict) -> str:
    product = CATALOG.get(case["product"])
    if product:
        for part in product.parts:
            if part.sku == case["finding"]["part"]:
                return part.name.lower()
    return "item"


def evidence_request(case: dict) -> str:
    if case.get("photo_requested") or case["finding"].get("photo_request"):
        return f"Please send a new photo showing the {part_name(case)} and where it fits in the same frame. Only take the photo if it’s safe."
    checks = case["finding"]["checks"]
    missing = []
    if not checks[0]["passed"]:
        missing.append("an invoice showing the order number, product code and purchase date")
    if case["finding"]["issue"] == "Damage" and case["photo"]["result"] == "missing":
        missing.append(f"a clear photo of the damaged {part_name(case)}")
    return "Please send " + " and ".join(missing or ["the requested evidence"]) + "."


def supply_message(case: dict, now: datetime) -> str:
    supply = case.get("supply", {})
    name = part_name(case)
    if supply.get("state") == "Delayed":
        message = f"The supplier has reported a delay with the {name}."
    else:
        message = f"We’re checking availability of the original {name}."
    eta = supply.get("eta")
    if eta and eta >= now.astimezone(IST).date().isoformat():
        date = datetime.fromisoformat(eta).strftime("%d %b %Y")
        return f"{message} The estimated arrival at our warehouse is {date}. We’ll confirm delivery separately."
    if eta:
        return f"{message} We’re checking whether it reached our warehouse and will update you once we know."
    return f"{message} We’ll share an update once we have a confirmed date."


def response_to_customer(case: dict, now: datetime) -> tuple[str, str] | None:
    """Classify the latest message without quoting customer text or internal notes."""
    contact = case.get("contact", {})
    if contact.get("safety") or contact.get("safety_history"):
        return "Safety review", "We’ll ask a manager to review the safety concern you raised."
    last = next((e for e in reversed(case["events"]) if e.get("channel")), None)
    if not last or last["title"] != "Customer replied":
        return None
    text = last["detail"].casefold()
    if re.search(r"\b(cancel\w*|stop|refund|hold off|no longer|don['’]t send)\b", text):
        return (
            "Change requested",
            "We’ve received your request to change the next step. Our team will review it and confirm what we can do.",
        )
    if case["status"] in {"Waiting", "Needs info"} and re.search(
        r"\b(photos?|images?|pictures?|invoice|proof)\b", text
    ):
        message = evidence_request(case)
        if "photo" in message and re.search(r"\b(whole|full|wide|entire|close[- ]?up)\b", text):
            message += " A wider view can help us locate the part as well."
        return "Evidence guidance", "Thanks for checking. " + message
    if case["status"] == "Manager review" and re.search(
        r"\b(fabric|colou?r|match|fit|size|compatible)\b", text
    ):
        return (
            "Compatibility check",
            "We’ll ask the reviewer to check the replacement against your original item before confirming a decision.",
        )
    if case["status"] == "Sourcing" and re.search(
        r"\b(when|date|eta|delivery|arrive|delay|update)\b", text
    ):
        return "Supplier update", supply_message(case, now)
    return None


def update_text(case: dict, stock: dict[str, int], now: datetime) -> tuple[str, str]:
    status, finding = case["status"], case["finding"]
    if status not in FINISHED and (response := response_to_customer(case, now)):
        return response
    if case.get("contact", {}).get("pending"):
        return (
            "Acknowledge reply",
            "Thanks for getting back to us. We’ll review your message before confirming the next step.",
        )
    if status == "Closed":
        return (
            "Closure",
            "Our review is complete and this case has been closed. Please quote your order number if you need more help.",
        )
    if status == "Approved":
        item = case.get("fulfillment", {}).get("name") or part_name(case)
        return (
            "Approval",
            f"Your replacement ({item}) has been approved and reserved at no charge. Please confirm your delivery address through our support channel.",
        )
    if status == "Sourcing":
        return "Supplier update", supply_message(case, now)
    if status == "Manager review":
        return (
            "Manager review",
            "Our team is reviewing a replacement option. We’ll confirm the outcome before arranging a replacement.",
        )
    if status in {"Waiting", "Needs info"} or (
        status == "Escalated" and finding.get("photo_request") and not case.get("photo_requested")
    ):
        return "Evidence request", evidence_request(case)
    if status == "In review":
        if stock.get(finding["part"], 0) <= 0:
            return (
                "Stock check",
                "We’re checking other options because the original part is currently out of stock.",
            )
        return (
            "Pending review",
            f"We’re reviewing a replacement for the {part_name(case)}. We’ll confirm the next step once the review is complete.",
        )
    if finding.get("options"):
        return (
            "Replacement options",
            "We’re checking available replacement options and will follow up before making any arrangements.",
        )
    return (
        "Specialist review",
        "A specialist will review the details of your case. We’ll follow up with the next steps.",
    )


def compose(case: dict, request: ComposeRequest, stock: dict[str, int], now: datetime) -> dict:
    if request.purpose == "Follow-up" and case["status"] in FINISHED:
        raise store.Conflict("This case is resolved. Prepare a final update instead.")
    reason, message = update_text(case, stock, now)
    safety = has_case_safety(case)
    if safety or case["finding"]["issue"] == "Damage":
        message += " Please avoid using the item until the issue is resolved."
    name = case["customer"].split()[0]
    if not re.fullmatch(r"[^\W\d_][^\W\d_’'-]*([’'-][^\W\d_]+)*", name):
        name = ""
    greeting = {"Formal": "Dear", "Warm": "Hi", "Concise": "Hello"}[request.tone]
    greeting = f"{greeting} {name}," if name else "Hello,"
    follow = request.purpose == "Follow-up"
    if (
        request.tone == "Warm"
        and (case.get("supply", {}).get("state") == "Delayed" or follow)
        and not message.startswith("Thanks")
    ):
        message = "Thank you for your patience. " + message
    intro = "Following up on" if follow else "Update on"
    subject = f"{intro} order {case['order']}"
    product = CATALOG.get(case["product"])
    context = f" for your {product.name}" if product and request.tone != "Concise" else ""
    if request.channel == "Chat":
        text = f"{greeting} {'following up' if follow else 'a quick update'} on order {case['order']}{context}. {message}"
    elif request.tone == "Concise":
        text = f"{greeting}\n\n{message}"
    else:
        sign = "Kind regards" if request.tone == "Formal" else "Thanks"
        text = f"{greeting}\n\n{intro} order {case['order']}{context}. {message}\n\n{sign},\nCustomer Support"
    return {
        "subject": subject if request.channel == "Email" else None,
        "text": text,
        "reason": reason,
    }


def record(
    db: Connection,
    case_id: int,
    action: ContactAction,
    *,
    manager: bool = False,
    at: datetime | None = None,
) -> dict:
    """Serialize with evidence changes and reservations, without invoking a delivery provider."""
    begin_write(db)
    case = load(db, case_id, action.version)
    now = at or store.now()
    contact = case.setdefault("contact", {})
    if case["status"] in FINISHED and not (action.action == "outgoing" and action.hours is None):
        raise store.Conflict("Resolved cases only accept a final contact record.")
    if contact.get("pending") and action.action not in {"reviewed", "incoming"}:
        raise store.Conflict("Review the incoming customer message first.")

    channel = None
    if isinstance(action, Acknowledge):
        if not contact.get("pending"):
            raise store.Conflict("There is no new message to review.")
        if contact.get("safety") and not manager:
            raise PermissionError("A manager must review this safety concern.")
        title, detail = "Customer reply reviewed", action.note
        contact.pop("pending")
        if contact.pop("safety", None):
            contact["safety_acknowledged_at"] = now.isoformat()
            if username := store.actor.get():
                contact["safety_acknowledged_by"] = username
            if contact.get("safety_history"):
                contact["safety_history"][-1]["acknowledged_at"] = now.isoformat()
    elif isinstance(action, CancelReminder):
        if not customer_due(case):
            raise store.Conflict("There is no scheduled customer follow-up.")
        title, detail = "Customer reminder cancelled", "Service deadlines are unchanged."
        contact["due"] = None
    elif isinstance(action, Reminder):
        due = now + timedelta(hours=action.hours)
        contact["due"] = due.isoformat()
        title, detail = (
            "Customer follow-up scheduled",
            due.astimezone(IST).strftime("%d %b %Y, %H:%M IST"),
        )
    else:
        channel, detail = action.channel, action.text
        contact["due"] = None
        if action.action == "incoming":
            if action.hours is not None:
                raise ValueError("Review the customer message before scheduling another contact.")
            title = "Customer replied"
            contact.setdefault("pending", now.isoformat())
            decision = assess_text_safety(detail)
            if decision.flagged:
                # Retire stale offers immediately. Acknowledging a message is
                # separate from clearing a safety concern.
                if case["status"] != "Waiting":
                    case["status"] = "Escalated"
                if "supply" in case:
                    case["supply"].update(state="Safety hold", follow_up_at=None)
                if "proposal" in case:
                    contact["held_proposal"] = case.pop("proposal")
                reply = "Please avoid using the item. A manager will review the safety concern."
                case["reply"] = reply
                finding = case["finding"]
                finding.update(
                    outcome="refer",
                    options=[],
                    photo_request=None,
                    reply=reply,
                    title="Safety review required",
                )
                finding["reasons"] = list(dict.fromkeys([*decision.reasons, *finding["reasons"]]))
                contact["safety"] = True
                contact["safety_source"] = decision.source
                contact["safety_probability"] = decision.probability
                contact["safety_reasons"] = list(decision.reasons)
                prior_at = contact.get("safety_reported_at")
                if not prior_at or now.isoformat() < prior_at:
                    contact["safety_reported_at"] = now.isoformat()
                contact.setdefault("safety_history", []).append(
                    {
                        "reported_at": now.isoformat(),
                        "source": decision.source,
                        "probability": decision.probability,
                        "reasons": list(decision.reasons),
                    }
                )
            elif not decision.semantic_available:
                contact["safety_semantic_error"] = decision.semantic_error
        else:
            title = "Customer contacted"
            if action.hours:
                contact["due"] = (now + timedelta(hours=action.hours)).isoformat()
    entry = store.event(title, detail, now)
    if channel:
        entry["channel"] = channel
    if contact.get("due"):
        entry["next_contact"] = contact["due"]
    case["events"].append(entry)
    case["version"] += 1
    return store.save_case(db, case_id, case)
