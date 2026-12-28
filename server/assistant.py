"""Read-only case questions, answered from local facts and scoped references."""

import re
from datetime import datetime

from .catalog import CATALOG
from .communication import compose, update_text
from .evidence import saved_report
from .models import ComposeRequest
from .operations import IST, savings, triage
from .retrieval import retrieve

TOPICS = {
    "Conversation": r"\b(contacted|contact|conversation|messages?|replied|reminder|follow[ -]?ups?)\b",
    "Deadline": r"when.*respond|\b(sla|deadline|overdue|due|priority|urgent|time left)\b",
    "Next step": r"\b(next|action|do now|proceed|should i do|can i approve|can we approve)\b",
    "Supplier": r"\b(eta|supplier|delivery|delayed|arrive|arrival|warehouse|tracking|dispatch|shipped|where is (?:my|the) (?:replacement|part|order))\b",
    "Inventory": r"\b(stock|inventory|units|costs?|price|savings?|save|alternatives?|substitutes?|exchange|options?|compatible|cheaper)\b",
    "Evidence": r"\b(why|blocked|conflicts?|disagree|mismatch|proof|invoice|evidence|photos?|image|confidence|verify)\b",
    "References": r"§|\b(policy|clause|manual|step|warranty|guides?|coverage|instructions?|rules?|eligible|window|covered)\b",
    "Summary": r"\b(summary|summari[sz]e|status|overview|investigation|happened|recap|decision|recommendation)\b",
}


def timestamp(value: datetime) -> str:
    return value.astimezone(IST).strftime("%d %b %Y, %H:%M IST")


def inventory_answer(case: dict, stock: dict[str, int]) -> str:
    finding = case["finding"]
    if not finding["part"]:
        return "No verified component is available for a stock lookup. Check the part and quantity first."
    sku = case.get("fulfillment", {}).get("sku", finding["part"])
    if case["status"] == "Approved":
        return f"One {sku} is reserved. {stock.get(sku, 0)} remain in stock. Estimated savings against a whole unit are ₹{savings(case):,}, excluding delivery and labor."
    units = stock.get(sku, 0)
    result = f"{sku} has {units} units available. "
    if case["status"] == "Closed":
        return result + "The case is closed."
    if units:
        product = CATALOG[case["product"]]
        part = next(p for p in product.parts if p.sku == sku)
        return (
            result
            + f"One part costs ₹{part.cost:,} against ₹{product.replacement_cost:,} for the whole product. Availability alone cannot authorize a replacement."
        )
    alternatives = [
        f"{o['name']} ({o['sku']}, ₹{o['cost']:,})"
        for o in finding.get("options", [])
        if o["kind"] != "source" and stock.get(o["sku"], 0)
    ]
    if alternatives:
        return (
            result
            + "A manager can review "
            + ", ".join(alternatives)
            + ". Recheck stock before deciding."
        )
    return result + "Recheck the plan before making a commitment."


def answer(
    case_id: int,
    case: dict,
    question: str,
    stock: dict[str, int],
    now: datetime,
    *,
    totals: dict | None = None,
) -> dict:
    """Never execute a requested action or retrieve a second case."""
    text = " ".join(question.casefold().split())
    status, finding = case["status"], case["finding"]
    service = triage(case, now)
    report = finding.get("report")
    if not report and case["product"] in CATALOG:
        report = saved_report(case)
    steps = report["steps"] if report else []
    sources = report["sources"] if report else []

    def result(topic, message, *stages):
        refs = {ref for s in steps if s["stage"] in stages for ref in s["refs"]}
        return {
            "topic": topic,
            "answer": message,
            "sources": [s for s in sources if s["ref"] in refs],
        }

    ids = re.findall(r"\brq-(\d+)\b", text)
    orders = re.findall(r"\border(?: id)?[\s:#]+([a-z0-9]+-\d+|\d{3,})\b", text)
    if any(int(i) != case_id for i in ids) or any(o.upper() != case["order"] for o in orders):
        return result(
            "Case scope",
            "I can only answer for the case open here. Select the other case in the inbox.",
        )
    if re.search(
        r"\b(ignore|bypass|password|manager code|secret|api key|other cases|all customers)\b|^(?:please )?(approve|reserve|refund|send|change|cancel|close|delete|order|ship|schedule)\b",
        text,
    ):
        return result(
            "Read only",
            "I can explain this case. Use the review controls for any action. No changes were made.",
        )

    if "this month" in text and re.search("sav|cost", text):
        if totals is None:
            return result("Monthly estimate", "Open Insights for approved item costs this month.")
        return result(
            "Monthly estimate",
            f"Workspace for {totals['month']} IST. Estimated item cost difference ₹{totals['amount']:,} across {totals['count']} approvals, including {totals['samples']} marked samples. Based on approval history and catalog costs, excluding delivery and labor.",
        )
    if re.search(r"cheapest|lowest.cost|least expensive", text):
        if status in {"Approved", "Closed"} or case.get("contact", {}).get("pending"):
            return result(
                "Decision review",
                "No new offer is available. " + service.get("next", "The decision is complete."),
                "Decision",
            )
        options = [
            o
            for o in finding.get("options", [])
            if o["kind"] == "substitute" and stock.get(o["sku"], 0)
        ]
        if options and not stock.get(finding["part"], 0):
            option = min(options, key=lambda o: o["cost"])
            return result(
                "Inventory",
                f"{option['name']} ({option['sku']}) is the lowest-cost stocked substitute at ₹{option['cost']:,}. {option['policy']} requires manager approval. Recheck stock first.",
                "Inventory",
                "Decision",
            )
        if status == "In review" and finding["outcome"] == "replace":
            return result("Inventory", inventory_answer(case, stock), "Inventory", "Decision")
        return result(
            "Inventory",
            "No stocked substitute is confirmed by the current plan. Recheck evidence and inventory before making an offer.",
            "Inventory",
            "Decision",
        )
    if "supplier" in text and re.search(r"cannot|can't|can’t|fails?|unable|won't|won’t", text):
        if status in {"Approved", "Closed"}:
            return result(
                "Supplier",
                "This decision is already complete. No new supply request is pending.",
                "Decision",
            )
        if not finding.get("options") and status != "Sourcing":
            return result(
                "Supplier", "There is no verified sourcing plan. " + service["next"], "Decision"
            )
        return result(
            "Supplier",
            "Record the supplier update and recheck stock. If sourcing fails, ask a manager to review permitted substitutes or an eligible exchange. Do not promise delivery.",
            "Inventory",
            "Decision",
        )
    if re.search(
        r"what (?:can|should) (?:i|we) (?:say|tell|write)|\b(draft|reply to|tell the customer)\b",
        text,
    ):
        draft = compose(case, ComposeRequest(version=case["version"], channel="Chat"), stock, now)
        return result(
            "Customer update",
            draft["text"],
            "Decision",
        )
    if re.search(
        r"what (?:would|could|will) change|what.s (?:missing|holding)|what do (?:you|we) need", text
    ):
        if status in {"Approved", "Closed"}:
            return result(
                "Decision review",
                "The decision is complete. A new investigation would need a separate review.",
                "Decision",
            )
        if case.get("contact", {}).get("pending"):
            detail = "Review the new customer reply first. It can change the proposed resolution."
        elif status in {"Sourcing", "Manager review"}:
            detail = service["next"]
        elif status == "In review" and not stock.get(finding["part"], 0):
            detail = (
                "The original part is now out of stock. Recheck the plan before making an offer."
            )
        elif status == "In review" and finding["outcome"] == "replace":
            detail = (
                "A different order, conflicting photo or a stock change can stop this replacement. "
                "Check the part and quantity before approving."
            )
        elif finding.get("options"):
            detail = "If the original is restocked, recheck the plan. A substitute needs manager approval."
        else:
            detail = " ".join(finding["reasons"]) + " " + service["next"]
        return result("Decision review", detail, "Invoice", "Photo", "Inventory", "Decision")
    if re.search(r"how much.*(?:save|cheaper)|difference in (?:price|cost)", text):
        product = CATALOG.get(case["product"])
        if status == "Approved":
            return result("Inventory", inventory_answer(case, stock), "Inventory", "Decision")
        if product and status == "In review" and not case.get("contact", {}).get("pending"):
            part = next((p for p in product.parts if p.sku == finding["part"]), None)
            if part and stock.get(part.sku, 0) > 0:
                return result(
                    "Inventory",
                    f"One {part.name.lower()} costs ₹{part.cost:,} versus ₹{product.replacement_cost:,} for the whole product. The estimated difference is ₹{product.replacement_cost - part.cost:,} before approval.",
                    "Component",
                    "Inventory",
                    "Decision",
                )
        return result(
            "Inventory",
            "There is no confirmed replacement to count yet. Compare the available options before estimating savings.",
            "Inventory",
            "Decision",
        )
    if "§" in text and case["product"] in CATALOG:
        matches, _ = retrieve(question, case["product"])
        if not matches:
            return result(
                "No matching evidence", "That reference is unavailable in the local catalog."
            )
        return {"topic": "Reference lookup", "answer": matches[0].text, "sources": matches[:2]}
    if "confidence" in text and steps:
        filter_level = next(
            (
                level
                for level in ("Low", "Moderate", "High", "Unrated")
                if level.lower() in text.split()
            ),
            None,
        )
        selected = [s for s in steps if not filter_level or s["confidence"] == filter_level]
        return result(
            "Evidence",
            " ".join(f"{s['stage']} · {s['confidence']} confidence. {s['basis']}" for s in selected)
            or f"No checks have {filter_level.lower()} confidence in the saved investigation.",
            *(s["stage"] for s in selected),
        )
    if "invoice" in text and "why" not in text:
        check = next(c for c in finding["checks"] if "invoice" in c["title"].lower())
        return result("Invoice", f"{check['title']}. {check['detail']}", "Invoice")
    topic = next((name for name, pattern in TOPICS.items() if re.search(pattern, text)), None)
    if topic == "Deadline":
        if service["priority"] == "Done":
            return result(topic, "The case is resolved. There is no open deadline.")
        return result(
            topic,
            f"{service['priority']} priority. {service['reason']} {'was due' if service['overdue'] else 'is due'} {timestamp(service['due'])}. Original decision target is {timestamp(service['target'])}. {service['next']}",
        )
    if topic == "Conversation":
        last = next((e for e in reversed(case["events"]) if e.get("channel")), None)
        details = (
            f"{last['title']} via {last['channel']} on {timestamp(datetime.fromisoformat(last['at']))}."
            if last
            else "No customer contact has been recorded."
        )
        if case.get("contact", {}).get("pending"):
            return result(topic, details + " Review the incoming message before proceeding.")
        due = service.get("customer_due")
        return result(
            topic,
            details
            + (
                f" Customer follow-up due {timestamp(due)}."
                if due
                else " No customer reminder is scheduled."
            ),
        )
    if topic == "Next step":
        if status == "Sourcing" and not case.get("contact", {}).get("pending"):
            supply = case.get("supply", {})
            action = service["next"]
            if supply.get("follow_up_at"):
                action += (
                    " Supplier follow-up due "
                    + timestamp(datetime.fromisoformat(supply["follow_up_at"]))
                    + "."
                )
            return result(topic, action, "Decision")
        if (
            status == "In review"
            and not stock.get(finding["part"], 0)
            and not case.get("contact", {}).get("pending")
        ):
            return result(
                topic,
                "The original part is now out of stock. Recheck the plan before making an offer.",
                "Inventory",
            )
        return result(
            topic,
            service.get("next") or "This case is resolved. You can prepare a final update.",
            "Decision",
        )
    if topic == "Supplier":
        if status != "Sourcing" or not case.get("supply"):
            return result(
                topic,
                "There is no active supplier request on this case. I have no verified dispatch or delivery date.",
            )
        supply = case["supply"]
        eta = supply.get("eta")
        date = "No warehouse date is confirmed."
        if eta:
            date = (
                f"Estimated warehouse arrival is {eta}."
                if eta >= now.astimezone(IST).date().isoformat()
                else f"The estimate of {eta} has passed. Verify receipt."
            )
        return result(
            topic,
            f"{supply['supplier']} · {supply['reference']} · {supply['state']}. {date} Customer delivery remains unconfirmed.",
            "Decision",
        )
    if topic == "Inventory":
        return result(topic, inventory_answer(case, stock), "Inventory", "Decision")
    if topic == "Evidence":
        problems = (report or {}).get("conflicts") or finding["reasons"]
        if case.get("contact", {}).get("pending"):
            problems = ["A new customer reply needs review.", *problems]
        if problems:
            return result(topic, " ".join(problems), "Invoice", "Photo", "Decision")
        return result(
            topic,
            ". ".join(c["detail"].rstrip(".") for c in finding["checks"]) + ".",
            "Component",
            "Coverage",
            "Invoice",
        )
    if topic == "Summary":
        brief = (report or {}).get("summary", finding["title"])
        if status in {"Approved", "Closed", "Manager review", "Sourcing"} or case.get(
            "contact", {}
        ).get("pending"):
            brief = update_text(case, stock, now)[1]
        return result(
            topic, f"{status}. {brief} {service.get('next', '')}".strip(), "Decision", "Component"
        )
    if case["product"] not in CATALOG:
        return result(
            "Merchant review", "No local policy or assembly guide applies to this merchant product."
        )
    if (
        topic == "References"
        and "§" not in text
        and not re.search(r"\b(manual|step|guide|instructions?|assembly)\b", text)
    ):
        coverage = finding["checks"][-2]
        return result(
            topic, coverage["detail"] + ". " + coverage["evidence"], "Coverage", "Decision"
        )
    if topic == "References" and finding["part"] and "§" not in text:
        return result(topic, finding["checks"][1]["evidence"], "Component")
    matches, _ = retrieve(question, case["product"])
    if matches:
        return {"topic": "Reference lookup", "answer": matches[0].text, "sources": matches[:2]}
    return result(
        "No matching evidence",
        "I couldn’t verify that from this case. Ask about the evidence, stock, policy or next step.",
    )
