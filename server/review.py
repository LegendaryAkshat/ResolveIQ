"""Workspace comparisons are advisory. A match never denies or approves a claim."""

from collections import defaultdict, deque
from datetime import datetime, timedelta

from .operations import IST, TERMINAL, savings


def flags_for(cases: list[dict]) -> dict[int, list[str]]:
    flags = {c["id"]: [] for c in cases}
    seen = {}
    approved = {}
    visits = defaultdict(deque)
    for case in sorted(cases, key=lambda c: (datetime.fromisoformat(c["created"]), c["id"])):
        case_id = case["id"]
        notes = flags[case_id]
        scope = bool(case.get("sample"))
        order = case.get("order")
        bill = case.get("invoice", {})
        part = case["finding"].get("part")
        purchase = bill.get("purchased")
        at = datetime.fromisoformat(case["created"])
        if "purchased" in bill.get("conflicts", []) or (
            purchase and purchase > at.date().isoformat()
        ):
            notes.append("Verify the purchase date against the original receipt.")
        if order:
            key = (scope, "order", order)
            prior = seen.get(key)
            if prior:
                notes.append(f"Same order as RQ-{prior['id']:04d}. Check for an open request.")
                old = prior.get("invoice", {}).get("purchased")
                if old and purchase and old != purchase:
                    notes.append("Purchase dates differ for the same order.")
            seen[key] = case
            component = (scope, order, part)
            if part and component in approved:
                notes.append(f"Replacement already approved in RQ-{approved[component]:04d}.")
            if part and case["status"] == "Approved":
                approved[component] = case_id
        if number := bill.get("number"):
            key = (scope, "invoice", number)
            if previous := seen.get(key):
                notes.append(
                    f"Invoice number also appears in RQ-{previous['id']:04d}. Verify the order."
                )
            seen[key] = case
        for digest in set(case.get("photo_ids", [])):
            key = (scope, "image", digest)
            if previous := seen.get(key):
                notes.append(
                    f"Identical photo in RQ-{previous['id']:04d}. Check the original evidence."
                )
            seen[key] = case
        customer = " ".join(case.get("customer", "").casefold().split())
        if customer:
            history = visits[scope, customer]
            while history and at - history[0] > timedelta(days=7):
                history.popleft()
            history.append(at)
            if len(history) >= 3:
                notes.append(
                    "At least three claims under this name in seven days. Confirm identity."
                )
    return flags


def monthly_costs(cases: list[dict], now: datetime) -> dict:
    month = now.astimezone(IST).strftime("%Y-%m")
    count = amount = samples = 0
    for c in cases:
        if c["status"] != "Approved":
            continue
        event = next((e for e in reversed(c["events"]) if e["title"] in TERMINAL), None)
        if not event:
            continue
        approved = datetime.fromisoformat(event["at"])
        if approved <= now and approved.astimezone(IST).strftime("%Y-%m") == month:
            count += 1
            amount += savings(c)
            samples += int(bool(c.get("sample")))
    return {"month": month, "count": count, "amount": amount, "samples": samples}
