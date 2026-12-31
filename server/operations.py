"""Read-only service targets for the fictional retailer. All clocks run continuously."""

import re
from datetime import datetime, timedelta, timezone

from .catalog import CATALOG

IST = timezone(timedelta(hours=5, minutes=30))
BODY_PART = (
    r"(?:hand|finger(?:nail)?|thumb|palm|toe|arm|wrist|skin|face|head|knee|ankle|eye|"
    r"hip|(?<!split )back|rib|shoulder|knuckle|lip|chest|neck|lap|calf|tailbone|"
    r"(?<!table )(?<!chair )(?<!sofa )(?<!front )(?<!rear )(?:leg|foot|feet))s?"
)
PERSON = (
    r"(?:me|us|him|her|them|someone|child|toddler|baby|infant|son|daughter|"
    r"father|mother|parent|spouse|wife|husband|guest|person|visitor|elderly)"
)
INJURY = (
    r"(?:cut|slic\w*|pinch\w*|punctur\w*|crush\w*|gash\w*|scrap\w*|slam\w*|smash\w*|"
    r"stabb?\w*|chok\w*|bang\w*|scalded|bruis\w*)"
)
SAFETY = re.compile(
    r"\b(?:injur\w*|hurt|collapsed|unsafe|fire|burn(?:ed|s|ing|t)?|scald\w*|dangerous|"
    r"bleeding|bled|drew blood|laceration|sprain\w*|concussion|stitch\w*|"
    r"bone fracture|fractured (?:my|his|her|their) [\w’']+|"
    r"electric(?:al)? shock|(?:threw|caused) sparks?|exposed wir\w*|"
    r"choking hazard|(?:almost|nearly) choked|choked on|"
    r"tip(?:ping)? hazard|sharp edge\w*|sharp (?:wire|staple|bracket)\w*|entrap\w*|"
    r"hospital\w*|urgent care|emergency room|er visit|ambulance|medical attention|"
    r"off[\s-]?gassing|(?:chemical|solvent|lacquer|toxic) (?:odor|odour|smell|fumes?)|fumes?|"
    r"breathing (?:difficult\w*|irritation|problem\w*|trouble)|shortness of breath|"
    r"asthma|headaches?|migraines?|allergic reaction|chemical burn|"
    r"(?:gave|gives|caused) (?:me |us |him |her |their |a |the |my [\w’']+ )?(?:a )?(?:rash|hives|asthma|headache)|"
    r"splinter (?:deep )?(?:under|in|into) (?:my|his|her|their) [\w’']+|"
    r"threw (?:me|us|him|her|them|my [\w’']+) onto|"
    r"banged (?:the back of )?(?:my|his|her|their) head|"
    r"(?:causing|caused) (?:a |the |my )?(?:[\w’']+ )?(?:fall|collapse)|"
    r"(?:gave way|tipped|collapsed|sheared off)\b[^.!?]{0,75}\b"
    rf"(?:onto|across|on|causing|fall|banged|hit|my |his |her |their )?(?:[\w’']+\s+){{0,3}}(?:{BODY_PART}|{PERSON}|fall)|"
    r"(?:i|we|he|she|they|someone|guest|child|toddler|baby|infant|wife|husband|mother|father|parent|son|daughter) fell\b|"
    r"fell (?:down|over|hard|flat|to the (?:floor|ground)|off the (?:chair|sofa|stool|seat|table))|"
    r"bruis(?:ed|ing|e)\s+(?:my|his|her|their)\s+[\w’']+|"
    r"(?:bruised|bruising)\s+(?:hip|wrist|knee|ankle|head|face|arm|hand|finger|toe|rib|shoulder|tailbone|calf|chest|back|lap)|"
    rf"(?:dropped|tipped|sheared off)\b[^.!?]{{0,65}}\b"
    rf"(?:onto|across|on)\s+(?:my |his |her |their |a |the )?(?:[\w’']+\s+){{0,2}}(?:{BODY_PART}|{PERSON})|"
    rf"{INJURY}\s+(?:me|my|his|her|their)\s+(?:[\w’']+\s+){{0,2}}{BODY_PART}|"
    rf"{INJURY}\s+(?:[\w’']+\s+){{0,2}}{BODY_PART}|"
    rf"{BODY_PART}\s+(?:(?:was|were|got|is)\s+)?(?:cut|sliced|pinched|punctured|crushed|bruised|fractured|bleeding|burned|scalded|stabbed|banged))\b",
    re.I,
)
TERMINAL = {"Replacement approved", "Manager approved replacement", "Closed after review"}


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
    reported_safety = bool(SAFETY.search(case["complaint"]))
    safety = reported_safety or bool(contact.get("safety"))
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
