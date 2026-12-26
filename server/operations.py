"""Read-only service targets for the fictional retailer. All clocks run continuously."""

import re
from datetime import datetime, timedelta, timezone

from .catalog import CATALOG

IST = timezone(timedelta(hours=5, minutes=30))
SAFETY = re.compile(
    r"\b(injur\w*|hurt|collapsed|unsafe|fire|burn\w*|dangerous|fell|bleeding)\b", re.I
)
TERMINAL = {"Replacement approved", "Manager approved replacement", "Closed after review"}


def triage(case: dict, now: datetime) -> dict:
    """Keep the original decision deadline independent of shorter follow-ups."""
    finding, status = case["finding"], case["status"]
    opened = datetime.fromisoformat(case["created"])
    safety = bool(SAFETY.search(case["complaint"]))
    hours = 4 if safety else 24 if finding["issue"] == "Damage" else 48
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
        follow_up = since("Photo request prepared", "Evidence request prepared") + timedelta(
            hours=24
        )
        task = "Customer follow-up"
    elif status == "Escalated" and finding.get("options"):
        action = "Compare a compatible replacement with sourcing the original."
    elif status == "Escalated" and finding.get("photo_request") and not case.get("photo_requested"):
        action = "Ask for a clearer product photo."
    if follow_up and follow_up < due:
        due, reason = follow_up, task
    if safety:
        action = "Prioritize specialist review of the reported safety concern."
        reason = "Safety concern"
    overdue = now >= due
    if safety or overdue:
        priority = "Urgent"
    elif delayed or status == "Manager review" or due - now <= timedelta(hours=6):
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
