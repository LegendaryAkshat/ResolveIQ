"""Read-only service targets for the fictional retailer. All clocks run continuously."""

from datetime import datetime, timedelta, timezone

from .catalog import CATALOG
from .safety import SAFETY, assess_safety

IST = timezone(timedelta(hours=5, minutes=30))
TERMINAL = {"Replacement approved", "Manager approved replacement", "Closed after review"}
__all__ = [
    "IST",
    "SAFETY",
    "TERMINAL",
    "assess_safety",
    "customer_due",
    "savings",
    "snapshot",
    "triage",
]


def customer_due(case: dict) -> datetime | None:
    """An open customer reply takes precedence over a planned reminder."""
    if case["status"] in {"Approved", "Closed"}:
        return None
    contact = case.get("contact", {})
    if contact.get("pending"):
        return None
    if contact.get("due"):
        return datetime.fromisoformat(contact["due"])
    if case["status"] == "Waiting" and "due" not in contact:
        for event in reversed(case["events"]):
            if event["title"] in {"Photo request prepared", "Evidence request prepared"}:
                return datetime.fromisoformat(event["at"]) + timedelta(hours=24)
    return None


def triage(case: dict, now: datetime) -> dict:
    """Keep the original decision deadline independent of shorter follow-ups."""
    finding, status = case["finding"], case["status"]
    opened = datetime.fromisoformat(case["created"])
    contact = case.get("contact", {})
    reported_safety = bool(SAFETY.search(case["complaint"])) or bool(finding.get("safety_source"))
    followup_safety_at = contact.get("safety_reported_at")
    safety_history = bool(contact.get("safety_history"))
    safety = (
        reported_safety or bool(contact.get("safety")) or bool(followup_safety_at) or safety_history
    )
    hours = 4 if reported_safety else 24 if finding["issue"] == "Damage" else 48
    target = opened + timedelta(hours=hours)
    finished = next(
        (datetime.fromisoformat(e["at"]) for e in case["events"] if e["title"] in TERMINAL), None
    )
    if status in {"Approved", "Closed"}:
        return {
            "priority": "Done",
            "manager": False,
            "overdue": False,
            "target": target,
            "completed": finished,
            "on_time": finished <= target if finished else None,
        }

    def since(*titles: str) -> datetime:
        for event in reversed(case["events"]):
            if event["title"] in titles:
                return datetime.fromisoformat(event["at"])
        return opened

    action = {
        "In review": "Check the recommendation and approve or escalate.",
        "Needs info": "Request the missing evidence.",
        "Waiting": "Follow up with the customer for evidence.",
        "Manager review": "Review the proposed replacement and record a decision.",
        "Escalated": "Check the reasons for specialist review.",
        "Sourcing": "Follow up with the supplier.",
    }[status]
    reason = f"{hours}h decision target"
    due = target
    follow_up = None
    delayed = False
    if status == "Sourcing":
        supply = case.get("supply", {})
        delayed = supply.get("state") == "Delayed"
        if supply.get("follow_up_at"):
            follow_up = datetime.fromisoformat(supply["follow_up_at"])
        else:
            follow_up = since("Sourcing requested") + timedelta(hours=24)
        if delayed:
            action = "Check the revised delivery date and update the customer."
        elif supply.get("eta"):
            action = "Verify arrival with the supplier before recording stock."
        task = "Supplier follow-up"
    elif status == "Manager review":
        follow_up = since("Manager approval requested") + timedelta(hours=12)
        task = "Manager decision"
    elif status == "Waiting":
        follow_up = since(
            "Photo request prepared", "Evidence request prepared", "Customer contacted"
        ) + timedelta(hours=24)
        task = "Customer follow-up"
    elif status == "Escalated" and finding.get("options"):
        action = "Compare a compatible replacement with sourcing the original."
    elif status == "Escalated" and finding.get("photo_request") and not case.get("photo_requested"):
        action = "Ask for a clearer product photo."
    if follow_up and follow_up < due:
        due, reason = follow_up, task
    reminder = customer_due(case)
    if reminder and reminder < due:
        due, reason = reminder, "Customer follow-up"
        action = "Review the draft and follow up with the customer."
    if contact.get("pending"):
        action = "Review the customer's latest message before proceeding."
        response_by = datetime.fromisoformat(contact["pending"]) + timedelta(hours=4)
        if response_by < due:
            due, reason = response_by, "Customer reply"
    if followup_safety_at:
        safety_due = datetime.fromisoformat(followup_safety_at) + timedelta(hours=4)
        if safety_due < due:
            due = safety_due
    if safety:
        action = "Prioritize specialist review of the reported safety concern."
        reason = "Safety concern"
    overdue = now >= due
    if safety or overdue:
        priority = "Urgent"
    elif (
        delayed
        or status == "Manager review"
        or contact.get("pending")
        or due - now <= timedelta(hours=6)
    ):
        priority = "High"
    else:
        priority = "Normal"
    return {
        "priority": priority,
        "target": target,
        "due": due,
        "overdue": overdue,
        "manager": status == "Manager review" or overdue or safety,
        "reason": reason,
        "next": action,
        "customer_due": reminder,
        "contact_due": bool(reminder and reminder <= now),
    }


def savings(case: dict) -> int:
    if case["status"] != "Approved":
        return 0
    if "fulfillment" in case:
        return case["fulfillment"]["savings"]
    product = CATALOG.get(case["product"])
    if product:
        for part in product.parts:
            if part.sku == case["finding"]["part"]:
                return product.replacement_cost - part.cost
    return 0


def snapshot(cases: list[dict], now: datetime) -> dict:
    entries = {}
    for case in cases:
        row = triage(case, now)
        created = datetime.fromisoformat(case["created"])
        row["opened_day"] = created.astimezone(IST).date()
        if completed := row.get("completed"):
            row["resolved_day"] = completed.astimezone(IST).date()
            row["duration"] = max(0, (completed - created).total_seconds())
        row["savings"] = savings(case)
        entries[case["id"]] = row
    return {"as_of": now, "today": now.astimezone(IST).date(), "cases": entries}
