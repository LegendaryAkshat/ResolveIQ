"""A claim flows through identification, evidence, coverage, stock and planning.

All stages work from the same dated snapshot. Only the review endpoint can
reserve stock. Rerunning an investigation has no external side effects.
"""

import logging
import os
import re
from datetime import date
from functools import wraps
from operator import or_
from time import perf_counter_ns
from typing import Annotated, TypedDict

from langgraph.graph import END, START, StateGraph
from langsmith import tracing_context

from .catalog import (
    CATALOG,
    COMPATIBLE,
    DAMAGE,
    EXCHANGE,
    MISSING,
    PROOF,
    REVIEW,
    SOURCING,
    STOCK,
    SUBSTITUTES,
    Part,
    Product,
)
from .complaint_analysis import (
    has_part_conflict,
    interpret_complaint,
    normalize_text,
)
from .evidence import explain, identity_conflicts, merchant_report, photo_conflicts
from .models import Check, Claim, Finding, Invoice, Option, Photo
from .operations import SAFETY
from .policy_defense import is_policy_manipulation
from .retrieval import suggest_part
from .semantic_classifier import predict_safety

# A catalog term can name the parent of the failed part or a different product.
# In these cases don't attach a SKU or offer a semantic fallback.
PART_CONFLICTS = {
    "AAR-01": r"(?:rear|back) (?:left |right )?leg|leg (?:cap|glide)",
    "LYN-02": r"handles?|knobs?|slides?|runners?|rails?|locks?|bottom panel",
    "NOL-03": r"(?:back(?:rest)?|throw|decorative) cushion|(?<!scuffing )(?<!scratching )covers?(?! (?:part|most|much|half) of\b)|zippers?|my (?:foot|leg)",
    "ELM-04": r"(?:fixed|top|bottom|rear|back) (?:shelf|board|panel)",
    "VED-05": r"screws?|bolts?|pins?|locks?|latches?",
    "RIV-06": r"right arm ?rest|backrest(?: cushion)?(?: seam)?",
    "SOL-07": r"chair|sofa|desk|my leg|caps?|glides?|feet|pads?|brackets?|apron(?: rail)?",
}


class State(TypedDict, total=False):
    timings: Annotated[dict[str, float], or_]
    claim: Claim
    invoice: Invoice
    photo: Photo
    today: date
    inventory: dict[str, int]
    local_only: bool
    skip_semantic: bool
    semantic_safety: dict | None
    invoice_conflicts: list[str]
    conflicts: list[str]
    visual: Check
    issue: str
    part: Part | None
    component: Check
    receipt: Check
    coverage: Check
    stock: Check
    finding: Finding


def reported_missing(text: str, part: Part) -> bool:
    """Require the missing-item phrase to refer to the selected part."""
    names = "|".join(re.escape(alias) for alias in part.aliases)
    name = rf"\b(?:{names})\b"
    # "Missing one of the bolts" or "arrived without the hardware kit" or "empty bag where the kit belongs".
    before = (
        r"\b(?:missing|without|(?:didn['’]t|did not) receive|short (?:of|one)|left out|"
        r"no|zero|found zero|missing (?:component|part|from [a-z ]+)|"
        r"empty (?:bag|pouch|pack(?:et)?|ziplock) where|"
        r"found nothing (?:inside|in) (?:the |my |an? )?(?:\w+ ){0,2}(?:bag|pouch|pack(?:et)?|box) for)"
        r"[:—,\s]+(?:one of )?(?:a |an |the |my |one |any )?(?:single )?(?:m\d+ |shelf |adjustable |pull out |bag of |packet of |entire |pack of )?"
    )
    # "A washer was missing from the bag". Avoid matching a different
    # subject after the part, e.g. "the bolts arrived but the manual is missing".
    after = (
        r"(?:,? (?:screws?|fasteners?|washers?|and [a-z]+))* (?:(?:itself|alone|with [a-z]+|for (?:my |the |our )?[a-z]{3} \d{2}) )?"
        r"(?:(?:is|are|was|were|seems|appears) (?:still |just |completely |genuinely |definitely |totally )?)?"
        r"(?:missing|not included|not in the (?:box|carton|bag|pouch)|not inside|not there(?: at all)?|absent|"
        r"(?:isn['’]t|is not|aren['’]t|are not) (?:in the (?:box|carton|bag|pouch)|in there|inside|included|packed)|"
        r"(?:wasn['’]t|was not|weren['’]t|were not) (?:packed|included|inside|there|in the (?:box|carton|pouch)|wrapped with it)|"
        r"(?:hasn['’]t|have not|haven['’]t|never) turned up|"
        r"omitted|never (?:came|arrived|made it|packed)|"
        r"(?:didn['’]t|did not) (?:come(?! with (?!the rest\b))|arrive)|left out)\b"
        r"(?=$|[.,!?;:—]| (?:from|of|in|on|with|when|at|and|for|today|please|only|"
        r"upon|after|during|since|straight|right|inside|still|yet|this|yesterday|earlier|my|the|so|at|altogether)\b)"
    )
    if re.search(
        name + r" (?:was |is )?(?:nowhere to be found|wasn't wrapped with it|isn't anywhere in)\b",
        text,
    ):
        return True
    if re.search(name + r" (?:assembly )?(?:instructions?|manual|guide)\b", text):
        return False
    # Labeled post-noun single quantities ("Qty: 1", "Count: 1", "Quantity missing: 1", "1 piece missing", "1 pc short").
    if re.search(
        r"(?:\b(?:qty|count|quantity(?: missing)?)\s*[:=]\s*(?:1|one)\b|\b(?:1|one) (?:pc|piece) (?:short|missing)\b|\b(?:1|one) short\b)",
        text,
    ) and re.search(r"\b(?:missing|short|never showed up|didn['’]t make it|not included)\b", text):
        return True
    # Informal phrasing: "missed the hardware kit ... nothing in the box for it".
    if re.search(r"\bmissed (?:the |a |an )?" + name, text) and re.search(
        r"\bnothing in the (?:box|carton|bag|pouch)\b", text
    ):
        return True
    return bool(re.search(before + name, text) or re.search(name + after, text))


def _filter_reassured_matches(text: str, matches: list[Part]) -> list[Part]:
    """Drop parts only named in a positive reassurance clause when another part is affected."""
    if len(matches) <= 1:
        return matches
    reassured = re.compile(
        r"\b(?:have (?:all |the )|intact|undamaged|fine|spotless|flawless|pristine|unblemished|unmarked|mint|like new|"
        r"(?:great|top|good|perfect) (?:condition|shape)|without a mark|"
        r"brand new|zero marks|no issues|no marks|no blemishes)\b"
    )
    clauses = re.split(r"[.!?;—]+|\b(?:but|however|though|although)\b", text)
    active: list[Part] = []
    for part in matches:
        hit_clauses = [
            c for c in clauses if any(re.search(rf"\b{re.escape(a)}\b", c) for a in part.aliases)
        ]
        if hit_clauses and all(
            reassured.search(c)
            and not re.search(
                r"\b(?:missing|broken|cracked|scratched|dented|absent|damaged|never came)\b", c
            )
            for c in hit_clauses
        ):
            continue
        active.append(part)
    return active or matches


def incident_guide(text: str, parts: tuple[Part, ...]) -> Part | None:
    """Disambiguate a fitting from its parent for a safety review only."""
    for part in parts:
        if part.name.lower().endswith(" kit") and any(
            re.search(
                rf"\b{re.escape(alias)} (?:on (?:the |a )?(?:middle |adjustable )?shelf )?(?:snapped|broke|failed)\b",
                text,
            )
            for alias in part.aliases
        ):
            return part
        if part.name.lower() == "left armrest" and re.search(
            r"\b(?:leaned|leant|sat|rested) on (?:the |a )?left arm\b", text
        ):
            return part
    return None


def identify(state: State) -> dict:
    claim = state["claim"]
    product = CATALOG[claim.product]
    text = normalize_text(claim.complaint)
    matches = [
        part
        for part in product.parts
        if any(re.search(rf"\b{re.escape(alias)}\b", text) for alias in part.aliases)
    ]
    pre_parsed = interpret_complaint(claim.complaint, matches)
    if pre_parsed.issue_type in {"Damage", "Missing part"} and len(matches) > 1:
        filtered = _filter_reassured_matches(text, matches)
        if len(filtered) != len(matches):
            matches = filtered
            parsed = interpret_complaint(claim.complaint, matches)
        else:
            parsed = pre_parsed
    else:
        parsed = pre_parsed
    issue = parsed.issue_type
    conflict = has_part_conflict(text, PART_CONFLICTS.get(claim.product))
    negated = parsed.issue_status in {
        "withdrawn",
        "resolved",
        "recovered",
        "historical",
        "negated",
    }
    part = matches[0] if len(matches) == 1 and not (conflict or negated) else None
    unclear_missing = (
        issue == "Missing part"
        and part is not None
        and not reported_missing(text, part)
        and parsed.recovery_status != "absent_confirmed"
        and not (
            parsed.quantities.missing == 1
            and parsed.quantities.expected is not None
            and not parsed.quantities.needs_review
        )
    )
    if unclear_missing:
        part = None
    clear = bool(
        part
        and issue != "Unclear"
        and parsed.issue_status == "active"
        and parsed.target_order == "current"
        and parsed.fulfillment_status == "none"
        and not parsed.quantities.zero_missing
        and parsed.customer_intent
        not in {
            "withdraw",
            "close_case",
            "report_resolved",
            "request_refund",
            "bypass_policy",
            "ask_help",
        }
        and not parsed.safety_flagged
        and not parsed.policy_bypass
        and not parsed.forwarded_or_quoted
        and not parsed.unsupported_language
        and not parsed.ambiguity_reasons
    )
    detail = f"{part.name} · {part.sku}" if part else "No single compatible component identified"
    reference = part
    # A reviewer can still use the assembly guide on a closed or unsafe report.
    # Only the actionable part may flow into stock and resolution planning.
    if parsed.issue_status in {"withdrawn", "resolved", "recovered"} or parsed.safety_flagged:
        if len(matches) == 1:
            reference = matches[0]
        elif parsed.safety_flagged:
            reference = incident_guide(text, product.parts)
    if parsed.forwarded_or_quoted:
        detail = "Forwarded or quoted third-party message requires specialist review."
    elif parsed.unsupported_language:
        detail = "Mixed-language complaint requires specialist review."
    elif parsed.target_order == "other_order":
        detail = (
            "The complaint directs the replacement to a different order. "
            "Verify which order is affected."
        )
    elif parsed.fulfillment_status in {"replacement_arrived", "refund_issued"}:
        detail = (
            "A replacement or refund has already been completed. "
            "Confirm before taking further action."
        )
    elif parsed.fulfillment_status in {"replacement_pending", "refund_pending"}:
        detail = "Check the status of the existing replacement or refund before issuing a new one."
    elif parsed.quantities.zero_missing:
        detail = "No missing or damaged quantity was reported. Confirm before taking action."
    elif parsed.issue_status in {"withdrawn", "resolved", "recovered"}:
        detail = "The customer withdrew the request, recovered the item, or reported the issue resolved. Confirm before taking action."
    elif parsed.issue_status == "historical":
        detail = (
            "The complaint refers to past or previously resolved damage. Confirm the current issue."
        )
    elif parsed.policy_bypass:
        detail = "Policy override instructions require specialist review."
    elif parsed.customer_intent == "request_refund":
        detail = "The customer requested a refund. A specialist must review refund eligibility."
    elif negated:
        detail = "The complaint may deny the reported issue. Confirm what needs replacing."
    elif parsed.safety_flagged:
        detail = "A safety incident requires manager review before any part can be issued."
    elif unclear_missing:
        detail = "The complaint names a component but does not clearly say it is missing."
    elif conflict:
        detail = "The description may refer to a different product or subcomponent. Check the assembly guide."
        # A named component can help the reviewer locate the fitting without
        # establishing which of them failed (e.g. a shelf versus its pin holes).
        if len(matches) == 1:
            reference = matches[0]
    elif parsed.ambiguity_reasons:
        detail = parsed.ambiguity_reasons[0]
    elif not matches and (suggestion := suggest_part(claim.product, claim.complaint)):
        detail = f"MiniLM suggests {suggestion.name.lower()} ({suggestion.sku}). Verify before proceeding."
        reference = suggestion
    return {
        "part": part,
        "issue": issue,
        "component": Check(
            summary=part.sku if part else "",
            title="Component identified" if clear else "Check component and cause",
            detail=detail,
            passed=clear,
            source=f"{product.name} assembly guide",
            evidence=reference.step
            if reference
            else "Confirm the component and quantity against the parts list.",
            guide_ref=reference.sku if reference else None,
        ),
    }


def validate_invoice(state: State) -> dict:
    claim, bill = state["claim"], state["invoice"]
    labels = {"order": "order ID", "product": "product SKU", "purchased": "purchase date"}
    conflicts = [f"The invoice lists more than one {labels[key]}." for key in bill.conflicts]
    if bill.order and bill.order != claim.order:
        conflicts.append(f"Invoice order {bill.order} differs from claim {claim.order}.")
    if bill.product and bill.product != claim.product:
        conflicts.append(f"Invoice SKU {bill.product} differs from claim {claim.product}.")
    if bill.catalog_matches and claim.product in CATALOG:
        conflicts.append(
            "The invoice also references a merchant product. Confirm the claimed item."
        )
    if bill.purchased and bill.purchased > state["today"]:
        conflicts.append("The purchase date is after the report date.")
    valid = not conflicts and all((bill.order, bill.product, bill.purchased))
    fields = (
        f"{bill.order or 'No order'} · {bill.product or 'No SKU'} · {bill.purchased or 'No date'}"
    )
    return {
        "invoice_conflicts": conflicts,
        "receipt": Check(
            summary=bill.order or "",
            title="Invoice matched" if valid else "Invoice needs verification",
            detail=" ".join(conflicts) or fields,
            passed=valid,
            source=f"Warranty {PROOF.ref} · {bill.method}",
            evidence=PROOF.text,
        ),
    }


def check_coverage(state: State) -> dict:
    clause = {"Damage": DAMAGE, "Missing part": MISSING}.get(state["issue"], REVIEW)
    purchased = state["invoice"].purchased
    covered = False
    if not clause.days:
        detail = "The reported issue needs clarification."
    elif not state["receipt"].passed or not purchased:
        detail = "Waiting for a matching invoice."
    else:
        age = (state["today"] - purchased).days
        covered = age <= clause.days
        detail = (
            f"Day {age} of {clause.days} · {clause.title}"
            if covered
            else f"{age} days since purchase · {clause.days}-day limit"
        )
    return {
        "coverage": Check(
            summary=clause.ref,
            title="Within warranty" if covered else "Coverage unconfirmed",
            detail=detail,
            passed=covered,
            source=f"Warranty {clause.ref}",
            evidence=clause.text,
        )
    }


def check_stock(state: State) -> dict:
    part = state["part"]
    units = state["inventory"].get(part.sku, 0) if part else 0
    detail = f"{units} available · {part.sku}" if part else "Waiting for component identification."
    return {
        "stock": Check(
            summary=f"{units} units",
            title="Stock available" if units else "Stock unavailable",
            detail=detail,
            passed=units > 0,
            source=f"Inventory · {STOCK.ref}",
            evidence=STOCK.text,
        )
    }


def photo_check(photo: Photo, issue: str, complaint: str) -> Check:
    """Only a consistent damage signal can support a part recommendation."""
    detail = photo.detail
    conflicts = photo_conflicts(photo, issue, complaint)
    passed = issue == "Damage" and photo.result == "damage" and not conflicts
    if photo.signal:
        if (
            photo.signal not in {"break", "scratch", "dent"}
            or photo.comparison != "similar"
            or (photo.score or 0) < 0.75
        ):
            passed = False
        if conflicts and photo.result == "damage" and photo.comparison == "similar":
            detail += " The visible damage differs from the complaint."
    return Check(
        summary="Visual signal" if photo.signal else "Sample",
        title="Damage indicated" if passed else "Photo needs review",
        detail=detail,
        passed=passed,
        source="Photo evidence",
        evidence=(
            "Confirm the product, defect and component against the merchant’s own documentation."
            if issue == "Merchant product"
            else {"Damage": DAMAGE, "Missing part": MISSING}.get(issue, REVIEW).text
        ),
    )


def photo_follow_up(claim: Claim, part: Part, photo: Photo) -> str:
    product = CATALOG[claim.product].name
    reason = (
        f"we couldn’t match the photo to your {product}."
        if photo.comparison in ("mismatch", "uncertain")
        else f"we couldn’t verify the damage to your {product}."
    )
    return (
        f"Hi {claim.customer.split()[0]}, {reason} "
        f"Could you send a new photo of the {part.name.lower()} for order {claim.order}? "
        "Please show the damage and where the part fits in the same frame. "
        "Use good lighting and avoid moving or using the damaged item."
    )


def replacement_options(product: Product, part: Part, stock: dict[str, int]) -> list[Option]:
    """Return permitted routes in order of preference for an unavailable part."""
    if stock.get(part.sku, 0) > 0:
        return []
    substitutes = [
        Option(
            kind="substitute",
            sku=alt.sku,
            name=alt.name,
            cost=alt.cost,
            savings=product.replacement_cost - alt.cost,
            policy=COMPATIBLE.ref,
            reason=alt.fit,
        )
        for alt in SUBSTITUTES
        if alt.original == part.sku and stock.get(alt.sku, 0) > 0
    ]
    options = sorted(substitutes, key=lambda item: (item.cost, item.sku))
    options.append(
        Option(
            kind="source",
            sku=part.sku,
            name=part.name,
            cost=part.cost,
            savings=product.replacement_cost - part.cost,
            policy=SOURCING.ref,
            reason="Request the original part from the supplier. Availability and timing are unconfirmed.",
        )
    )
    if not substitutes and stock.get(product.sku, 0) > 0:
        options.append(
            Option(
                kind="exchange",
                sku=product.sku,
                name=product.name,
                cost=product.replacement_cost,
                savings=0,
                policy=EXCHANGE.ref,
                reason="No compatible part is available. Document why the customer cannot wait for sourcing.",
            )
        )
    return options


def reconcile(state: State) -> dict:
    claim = state["claim"]
    conflicts = state["invoice_conflicts"] + identity_conflicts(claim, state["invoice"])
    return {
        "conflicts": conflicts,
        "visual": photo_check(state["photo"], state["issue"], claim.complaint),
    }


def plan(state: State) -> dict:
    claim, part, issue = state["claim"], state["part"], state["issue"]
    receipt, component = state["receipt"], state["component"]
    coverage, stock = state["coverage"], state["stock"]
    photo = state["photo"]
    checks = [receipt, component]
    photo_request = None
    refer, request = list(state["conflicts"]), []
    det_safety = bool(SAFETY.search(claim.complaint))
    sem = state.get("semantic_safety") or {}
    sem_safety = bool(sem.get("flagged"))
    safety_flagged = det_safety or sem_safety
    safety_source = (
        "hybrid"
        if det_safety and sem_safety
        else "rules"
        if det_safety
        else "minilm"
        if sem_safety
        else None
    )
    safety_probability = sem.get("probability")
    if safety_flagged:
        refer.append("A safety concern requires priority human review.")
    if not component.passed:
        refer.append("A specialist needs to confirm the issue, part and quantity.")
    if not receipt.passed and not state["invoice_conflicts"]:
        request.append("an invoice showing the order ID, SKU and purchase date")
    if issue == "Damage" or photo.result != "missing":
        check = state["visual"]
        checks.append(check)
        if photo.result == "missing":
            request.append("a clear close-up of the damaged area")
        elif (
            not check.passed
            and issue == "Damage"
            and photo.result == "unclear"
            and photo.signal == "uncertain"
            and photo.comparison == "uncertain"
            and photo.score is not None
            and photo.score < 0.5
            and not photo.conflict
            and not state["conflicts"]
            and not safety_flagged
            and all(c.passed for c in (receipt, component, coverage, stock))
        ):
            request.append("a sharper photo showing the damage and where the part fits")
        elif not check.passed:
            refer.append(check.detail)
            # Only a reviewer can reopen a photo referral. A different image
            # cannot fix an ambiguous part, a policy exclusion or missing stock.
            if (
                issue == "Damage"
                and part
                and not state["conflicts"]
                and not safety_flagged
                and photo.result != "unavailable"
                and all(c.passed for c in (receipt, component, coverage, stock))
            ):
                photo_request = photo_follow_up(claim, part, photo)
    if receipt.passed and issue != "Unclear" and not coverage.passed:
        refer.append("The claim falls outside the standard reporting window.")
    product = CATALOG[claim.product]
    options = []
    if part and not stock.passed:
        if not refer and not request and not safety_flagged:
            options = replacement_options(product, part, state["inventory"])
        refer.append("The compatible part is out of stock.")
    checks.extend([coverage, stock])
    intro = f"Hi {claim.customer.split()[0]}, thanks for reaching out about your {product.name}."
    if refer:
        outcome = "refer"
        message = "We need a specialist to review your case. We’ll follow up with the next steps."
        if options:
            message = (
                f"The original {part.name.lower()} is out of stock. "
                "We’re checking replacement options and will confirm the next step with you."
            )
    elif request:
        outcome = "request"
        message = f"Could you send us {' and '.join(request)} so we can check your claim?"
    else:
        outcome = "replace"
        message = (
            f"I’m sorry about the {part.name.lower()}. We can offer a replacement "
            "part at no charge. There’s no need to return the whole item. "
            "Please confirm your delivery address."
        )
    if issue == "Damage":
        message += " Please avoid using the item until the issue is resolved."
    subject = {"Damage": "Damaged", "Missing part": "Missing"}.get(issue, "Check")
    title = f"{subject} {part.name.lower()}" if part else f"{product.name} issue"
    if part and issue == "Damage" and "crack" in claim.complaint.lower():
        title = f"Cracked {part.name.lower()}"
    return {
        "finding": Finding(
            title=title,
            issue=issue,
            part=part.sku if part else None,
            checks=checks,
            outcome=outcome,
            reasons=refer + [f"Request {item}." for item in request],
            reply=f"{intro} {message}",
            photo_request=photo_request,
            options=options,
            safety_probability=safety_probability,
            safety_source=safety_source,
        )
    }


def document(state: State) -> dict:
    claim, finding, photo = state["claim"], state["finding"], state["photo"]
    conflicts = state["conflicts"] + photo_conflicts(photo, finding.issue, claim.complaint)
    report = explain(finding, photo, state["invoice"], claim.product, claim.complaint, conflicts)
    return {"finding": finding.model_copy(update={"report": report})}


def draft(state: State) -> dict:
    """Opt-in generation sees only selected sources and the permitted offer."""
    if state.get("local_only"):
        return {}
    claim = state.get("claim")
    if state["finding"].safety_source or (claim and is_policy_manipulation(claim.complaint)):
        return {}
    model = os.getenv("RESOLVEIQ_DRAFT_MODEL")
    if not model or not os.getenv("OPENAI_API_KEY"):
        return {}
    from openai import OpenAI

    finding = state["finding"]
    greeting, _, body = finding.reply.partition(", ")
    if finding.report:
        sources = "\n".join(f"{s.ref} {s.title}: {s.text}" for s in finding.report.sources)
    else:
        sources = "\n".join(f"{c.source}: {c.evidence}" for c in finding.checks if c.passed)
    try:
        result = OpenAI(timeout=12, max_retries=0).responses.create(
            model=model,
            store=False,
            max_output_tokens=240,
            instructions=(
                "Polish this support reply in under 80 words. Keep the decision, requests "
                "and any safety advice exactly equivalent. Do not add a greeting, sign-off, "
                "facts, delivery promises, dates, or prices. Use the policy only as context."
            ),
            input=f"Reference material:\n{sources}\nPermitted reply:\n{body}",
        )
        if result.output_text.strip():
            return {
                "finding": finding.model_copy(
                    update={"reply": f"{greeting}, {result.output_text.strip()}", "writer": model}
                )
            }
    except Exception:
        logging.exception("Draft generation unavailable, using the local reply")
    return {}


def timed(label, task):
    """LangGraph merges independent node timings even when checks run in parallel."""

    @wraps(task)
    def run(state: State):
        start = perf_counter_ns()
        output = task(state)
        elapsed = (perf_counter_ns() - start) / 1_000_000
        return {**output, "timings": {label: round(elapsed, 3)}}

    return run


def build_graph():
    graph = StateGraph(State)
    graph.add_node("identify", timed("Component", identify))
    graph.add_node("validate_invoice", timed("Invoice", validate_invoice))
    graph.add_node("check_coverage", timed("Coverage", check_coverage))
    graph.add_node("check_stock", timed("Inventory", check_stock))
    graph.add_node("reconcile", timed("Evidence reconciliation", reconcile))
    graph.add_node("plan", timed("Decision", plan))
    graph.add_node("document", timed("References", document))
    graph.add_node("draft", timed("Draft", draft))
    graph.add_edge(START, "identify")
    graph.add_edge(START, "validate_invoice")
    graph.add_edge("identify", "check_stock")
    graph.add_edge(["identify", "validate_invoice"], "check_coverage")
    graph.add_edge(["identify", "validate_invoice"], "reconcile")
    graph.add_edge(["check_stock", "check_coverage", "reconcile"], "plan")
    graph.add_edge("plan", "document")
    graph.add_edge("document", "draft")
    graph.add_edge("draft", END)
    return graph.compile()


workflow = build_graph()


def review_merchant_product(claim: Claim, bill: Invoice, today: date, photo: Photo) -> Finding:
    """A catalog entry establishes identity only. Demo policies and parts do not apply."""
    match = next((m for m in bill.catalog_matches if m.sku == claim.product), None)
    if not match:
        raise ValueError("Select a product found on the attached invoice.")
    review = validate_invoice({"claim": claim, "invoice": bill, "today": today})
    reasons = list(review["invoice_conflicts"])
    if not review["receipt"].passed and not reasons:
        reasons.append("Verify the purchase details on the original invoice.")
    if match.via == "Check OCR":
        reasons.append(f"Confirm the scanned code {match.code} against {match.sku}.")
    reasons.append("A specialist must check the merchant’s warranty, parts and stock.")
    product = Check(
        title="Confirm scanned model" if match.via == "Check OCR" else "Product identified",
        summary=match.sku,
        detail=match.name,
        passed=match.via != "Check OCR",
        source="Local product catalog",
        evidence=f"{match.via} · {match.code} · {bill.method}",
    )
    receipt = review["receipt"].model_copy(
        update={
            "source": "Merchant invoice",
            "evidence": "Check the order, model and purchase date on the original invoice.",
        }
    )
    checks = [product, receipt]
    if photo.result != "missing":
        check = photo_check(photo, "Merchant product", claim.complaint)
        checks.append(check)
        reasons.append(check.detail)
    return Finding(
        title=match.name,
        issue="Merchant product",
        report=merchant_report(
            checks,
            review["invoice_conflicts"]
            + photo_conflicts(photo, "Merchant product", claim.complaint),
        ),
        part=None,
        checks=checks,
        outcome="refer",
        reasons=reasons,
        reply=(
            f"Hi {claim.customer.split()[0]}, thanks for getting in touch about order {claim.order}. "
            "We’ll review the product and warranty details and follow up with the next steps."
        ),
    )


def investigate(
    claim: Claim,
    invoice: Invoice,
    photo: Photo,
    today: date,
    inventory: dict[str, int],
    *,
    local_only: bool = False,
    record_times: bool = False,
    skip_semantic: bool = False,
) -> Finding:
    sem_payload: dict | None = None
    if not skip_semantic:
        sem_res = predict_safety(claim.complaint)
        if sem_res.available:
            sem_payload = {
                "flagged": sem_res.flagged,
                "probability": sem_res.probability,
                "model_version": sem_res.model_version,
            }
    if claim.product not in CATALOG:
        finding = review_merchant_product(claim, invoice, today, photo)
        det_safety = bool(SAFETY.search(claim.complaint))
        sem_safety = bool(sem_payload and sem_payload.get("flagged"))
        if det_safety or sem_safety:
            source = "hybrid" if det_safety and sem_safety else "rules" if det_safety else "minilm"
            return finding.model_copy(
                update={
                    "outcome": "refer",
                    "options": [],
                    "reasons": [
                        "A safety concern requires priority human review.",
                        *finding.reasons,
                    ],
                    "safety_source": source,
                    "safety_probability": sem_payload.get("probability") if sem_payload else None,
                }
            )
        return finding.model_copy(
            update={
                "safety_probability": sem_payload.get("probability") if sem_payload else None,
            }
        )
    # Graph inputs contain customer evidence. Only the separate synthetic trace runner exports runs.
    with tracing_context(enabled=False):
        result = workflow.invoke(
            {
                "claim": claim,
                "invoice": invoice,
                "photo": photo,
                "today": today,
                "inventory": inventory,
                "local_only": local_only,
                "skip_semantic": skip_semantic,
                "semantic_safety": sem_payload,
            }
        )
    finding = result["finding"]
    if record_times:
        finding.report.timings_ms = result["timings"]
    return finding
