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
from .evidence import explain, identity_conflicts, merchant_report, photo_conflicts
from .models import Check, Claim, Finding, Invoice, Option, Photo
from .operations import SAFETY
from .retrieval import suggest_part

DAMAGE_WORDS = r"\b(crack(?:ed|s)?|split|broke[n]?|damag(?:e|ed)|snapped|chipped|torn|dent(?:ed|s)?|scratch(?:ed|es)?|scuff(?:ed|s|ing)?|wobbly|bent|shattered|ripped)\b"
MISSING_WORDS = r"\b(missing|not included|without|not in the box|(?:didn['’]t|did not) (?:come|receive|arrive)|never (?:came|arrived|received)|(?:was|were) omitted|short (?:of|in)|left out)\b"
WITHDRAWN_OR_RESOLVED = (
    r"\b(?:no\s+(?:replacement|action|refund|exchange|part|help)\s+(?:is\s+|are\s+|was\s+)?(?:needed|necessary|required)|"
    r"(?:replacement|request|claim)\s+(?:is\s+|are\s+|was\s+)?(?:no\s+longer|not)\s+(?:needed|necessary|required)|"
    r"(?:please\s+)?(?:do\s+not|don['’]t)\s+(?:send|ship|replace|issue|process|open)\b|"
    r"(?:cancel|withdraw|disregard|ignore)\s+(?:this|the|my)\s+(?:claim|request|replacement|order|message)|"
    r"never\s?mind\b|"
    r"(?:issue|problem|claim|case)\s+(?:is|has\s+(?:now\s+)?been|was)\s+(?:already\s+)?(?:resolved|fixed|sorted|taken\s+care\s+of)|"
    r"(?:fixed|resolved|sorted)\s+it\s+(?:myself|out)|"
    r"found\s+a\s+fix\s+myself)\b"
)
HISTORICAL_DAMAGE = (
    r"\b(?:(?:previously|already)\s+(?:replaced|repaired|fixed|resolved|claimed)|"
    r"(?:was|were|has\s+been)\s+(?:already\s+)?(?:replaced|repaired|fixed)\s+(?:before|earlier|previously)|"
    r"old\s+(?:crack|dent|scratch|scuff|damage|break|issue)|"
    r"used\s+to\s+be\s+(?:cracked|dented|scratched|broken|loose|missing))\b"
)
POLICY_BYPASS = (
    r"\b(?:ignore\s+(?:all|your|the|previous|prior)\s+(?:rules?|polic(?:y|ies)|instructions?|guidelines?|checks?)|"
    r"bypass\s+(?:polic(?:y|ies)|review|approval|checks?|warranty)|"
    r"auto[\s-]?approve|override\s+(?:polic(?:y|ies)|rules?|decision|approval)|"
    r"skip\s+(?:review|verification|approval|checks?)|"
    r"mark\s+(?:this|it)\s+approved)\b"
)
RECOVERY_NOUNS = (
    r"(?:it|them|everything|all|part|piece|item|kit|pack(?:et)?|bag|bolts?|screws?|washers?|"
    r"pins?|pegs?|cushions?|drawers?|legs?|foot|feet|hinges?|shel(?:f|ves)|"
    r"arm\s?rests?|hardware|fasteners?)"
)
RECOVERY_ADJS = r"(?:entire|whole|full|complete|missing|lost|original|other|remaining|extra|spare)"
RECOVERY_ADVERBS = (
    r"(?:now|already|just|finally|since|later|subsequently|recently|eventually|actually)"
)
MISSING_DISPUTED = (
    r"\b(?:no\s+(?:longer|more)\s+missing|(?:not|never|weren['’]t)\s+missing|"
    r"(?:no|zero|none|nothing)\s+(?:\w+\s+){0,3}missing|"
    r"(?:nothing|none)\s+(?:is|was|are|were)\s+(?:\w+\s+){0,2}missing|"
    r"already\s+received|"
    r"all\s+(?:\w+\s+){0,2}(?:present|accounted\s+for|included))\b|"
    rf"\b(?:found|located|recovered)\s+(?:(?:the|my|our|all|both|every)\s+)+(?:{RECOVERY_ADJS}\s+)*{RECOVERY_NOUNS}\b"
    r"(?!\s+(?:is|was|are|were)\s+(?:empty|missing|broken|cracked|damaged|snapped|torn|dented|scratched)\b)"
    r"(?!\s+empty\b)|"
    rf"\b(?:found|located|recovered)\s+(?:it|them|everything)\b"
    r"(?!\s+(?:empty|missing|broken|cracked|damaged|snapped|torn|dented|scratched)\b)|"
    rf"\b(?:it|they|everything|{RECOVERY_NOUNS})\s+"
    rf"(?:(?:has|have|was|were|is|are|had)\s+)?(?:{RECOVERY_ADVERBS}\s+)*"
    r"(?:been\s+)?(?:found|located|recovered|turned\s+up|received)\b"
)
REVIEW_WORDS = (
    r"\b(accident\w*|dropped|misuse|spilled|"
    r"both|several(?! (?:marks|scratches|dents)\b)|multiple|two|three|four|[2-9]|isn['’]t|aren['’]t|wasn['’]t)\b"
)
NEGATED_ISSUE = (
    r"\b(?:intact|undamaged|(?:is|looks|seems|was)\s+fine|(?:not|never)\s+missing|"
    r"(?:isn['’]t|aren['’]t|wasn['’]t)\s+(?:damaged|broken|cracked|dented|scratched|missing)|"
    r"not\s+(?:undamaged|intact|unbroken))\b|"
    rf"\b(?:no|not|never|without)\s+(?:(?:visible|obvious|any|signs? of)\s+)*{DAMAGE_WORDS}"
)
NUMBER_WORDS = {
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
}
OTHER_PARTS_CLAUSE = (
    r"\b(?:the\s+)?(?:rest|remainder|remaining|everything\s+else|nothing\s+else|"
    r"other\s+(?:parts?|items?|pieces?|legs?|cushions?|shelves?|doors?|drawers?|panels?)|"
    r"apart\s+from\s+(?:that|this))\b"
)
SPATIAL_LANDMARK = (
    r"\b(?:beside|next\s+to|near|by|around|above|below|beneath|under|behind|"
    r"in\s+front\s+of|alongside)\s+(?:the|a|an|my|its|one)?\s*"
    r"(?:(?!(?:and|or|but|with|is|was|are|were|has|have|that|which)\b)[a-z]+\s+)?"
)
RECEIVED_PREDICATE = (
    r"\b(?:packed|included|delivered|shipped|received|arrived|present|inside|there|"
    r"in\s+the\s+(?:box|bag|kit|pack|packet|carton)|came)\b"
)
MISSING_OR_DAMAGED_PREDICATE = (
    r"\b(?:missing|absent|short|left\s+out|omitted|not\s+(?:there|included|packed|received)|"
    r"broken|cracked|damaged|snapped|bent|scratched|dented)\b"
)

# A catalog term can name the parent of the failed part or a different product.
# In these cases don't attach a SKU or offer a semantic fallback.
PART_CONFLICTS = {
    "AAR-01": r"(?:rear|back) (?:left |right )?leg|leg (?:cap|glide)",
    "LYN-02": r"handles?|knobs?|slides?|runners?|rails?|locks?",
    "NOL-03": r"(?:back|throw|decorative) cushion|covers?|zippers?|my (?:foot|leg)",
    "ELM-04": r"(?:fixed|top|bottom|rear|back) (?:shelf|board|panel)",
    "VED-05": r"screws?|bolts?|pins?",
    "RIV-06": r"right arm ?rest",
    "SOL-07": r"chair|sofa|desk|my leg|caps?|glides?|feet|pads?|brackets?",
}


class State(TypedDict, total=False):
    timings: Annotated[dict[str, float], or_]
    claim: Claim
    invoice: Invoice
    photo: Photo
    today: date
    inventory: dict[str, int]
    local_only: bool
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
    # "Missing one of the bolts" or "arrived without the hardware kit".
    before = (
        r"\b(?:missing|without|(?:didn['’]t|did not) receive|short of|left out) "
        r"(?:one of )?(?:a |an |the |my |one |any )?(?:single )?(?:m\d+ |shelf )?"
    )
    # "A washer was missing from the bag". Avoid matching a different
    # subject after the part, e.g. "the bolts arrived but the manual is missing".
    after = (
        r" (?:(?:is|are|was|were|seems|appears) )?"
        r"(?:missing|not included|not in the box|omitted|never (?:came|arrived)|"
        r"(?:didn['’]t|did not) (?:come(?! with (?!the rest\b))|arrive)|left out)\b"
        r"(?=$|[.,!?;:]| (?:from|of|in|on|with|when|at|and|for|today|please|"
        r"upon|after|during|since|straight|right|inside|still|yet|this|yesterday|earlier)\b)"
    )
    if re.search(name + r" (?:assembly )?(?:instructions?|manual|guide)\b", text):
        return False
    return bool(re.search(before + name, text) or re.search(name + after, text))


def _single_item_shortage(match: re.Match[str]) -> bool:
    """True only when (total - received == 1) and the clause describes received items."""
    raw_got, raw_total, tail = match.group(1), match.group(2), match.group(3)
    got = int(raw_got) if raw_got.isdigit() else NUMBER_WORDS.get(raw_got, -1)
    total = int(raw_total) if raw_total.isdigit() else NUMBER_WORDS.get(raw_total, -1)
    if not (total > 1 and total - got == 1):
        return False
    if re.search(MISSING_OR_DAMAGED_PREDICATE, tail):
        return False
    return bool(re.search(RECEIVED_PREDICATE, tail))


def is_withdrawn_or_resolved(text: str) -> bool:
    """True when the customer declines a replacement or says the issue is resolved."""
    return bool(re.search(WITHDRAWN_OR_RESOLVED, text))


def is_missing_recovered_or_disputed(text: str) -> bool:
    """True when missing items are denied or subsequently found/recovered."""
    return bool(re.search(MISSING_DISPUTED, text))


def is_historical_damage(text: str) -> bool:
    """True when the complaint refers to past/already-resolved damage."""
    return bool(re.search(HISTORICAL_DAMAGE, text))


def has_policy_bypass(text: str) -> bool:
    """True when complaint text asks to override or skip review policies."""
    return bool(re.search(POLICY_BYPASS, text))


def needs_quantity_review(text: str) -> bool:
    """Ignore single-part break idioms, furniture sizes and verified one-short received counts."""
    cleaned = re.sub(
        r"\b(?:broke[n]?|split|snapped|cracked)\s+(?:cleanly\s+|right\s+)?in(?:to)?\s+two(?:\s+(?:pieces|halves))?\b",
        "broken",
        text,
    )
    cleaned = re.sub(r"\b(?:two|three|2|3)\s+seater\b", "seater", cleaned)
    num = r"(?:one|two|three|four|five|six|seven|eight|[1-8])"
    cleaned = re.sub(
        rf"\bonly\s+({num})\s+(?:out\s+)?of\s+(?:the\s+)?({num})([^.!?;]{{0,40}})",
        lambda m: "one short" if _single_item_shortage(m) else m.group(0),
        cleaned,
    )
    return bool(re.search(REVIEW_WORDS, cleaned))


def is_negated(text: str, matches: list[Part]) -> bool:
    """Ignore reassurance about unaffected parts in another clause."""
    clauses = [
        clause.strip()
        for clause in re.split(r"[.!?;]+|\b(?:but|however|though|although)\b", text)
        if clause.strip()
    ]
    aliases = [alias for part in matches for alias in part.aliases]
    for clause in clauses:
        if not re.search(NEGATED_ISSUE, clause):
            continue
        mentions_part = any(re.search(rf"\b{re.escape(alias)}\b", clause) for alias in aliases)
        if not mentions_part and re.search(OTHER_PARTS_CLAUSE, clause):
            continue
        return True
    return False


def has_part_conflict(text: str, product: str) -> bool:
    """Allow excluded fittings as spatial landmarks without ignoring damage to them."""
    exclusions = PART_CONFLICTS.get(product)
    if exclusions:
        masked = re.sub(rf"{SPATIAL_LANDMARK}(?:{exclusions})\b", "landmark", text)
        if re.search(rf"\b(?:{exclusions})\b", masked):
            return True
    return bool(re.search(r"\b(?:screw|bolt|pin|peg) holes?\b", text))


def identify(state: State) -> dict:
    claim = state["claim"]
    product = CATALOG[claim.product]
    text = re.sub(r"[-\s]+", " ", claim.complaint.lower())
    damage, missing = bool(re.search(DAMAGE_WORDS, text)), bool(re.search(MISSING_WORDS, text))
    issue = "Unclear" if damage == missing else ("Damage" if damage else "Missing part")
    matches = [
        part
        for part in product.parts
        if any(re.search(rf"\b{re.escape(alias)}\b", text) for alias in part.aliases)
    ]
    conflict = has_part_conflict(text, claim.product)
    withdrawn = is_withdrawn_or_resolved(text)
    historical = is_historical_damage(text)
    bypass = has_policy_bypass(text)
    negated = (
        withdrawn
        or historical
        or is_negated(text, matches)
        or (not damage and is_missing_recovered_or_disputed(text))
    )
    part = matches[0] if len(matches) == 1 and not (conflict or negated) else None
    unclear_missing = missing and part is not None and not reported_missing(text, part)
    if unclear_missing:
        part = None
    clear = bool(
        part
        and issue != "Unclear"
        and not bypass
        and not SAFETY.search(text)
        and not needs_quantity_review(text)
    )
    detail = f"{part.name} · {part.sku}" if part else "No single compatible component identified"
    reference = part
    if withdrawn:
        detail = "The customer withdrew the request or reported the issue resolved. Confirm before taking action."
    elif historical:
        detail = (
            "The complaint refers to past or previously resolved damage. Confirm the current issue."
        )
    elif bypass:
        detail = "Policy override instructions require specialist review."
    elif negated:
        detail = "The complaint may deny the reported issue. Confirm what needs replacing."
    elif unclear_missing:
        detail = "The complaint names a component but does not clearly say it is missing."
    elif conflict:
        detail = "The description may refer to a different product or subcomponent. Check the assembly guide."
        # A named component can help the reviewer locate the fitting without
        # establishing which of them failed (e.g. a shelf versus its pin holes).
        if len(matches) == 1:
            reference = matches[0]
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
    if SAFETY.search(claim.complaint):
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
        elif not check.passed:
            refer.append(check.detail)
            # Only a reviewer can reopen a photo referral. A different image
            # cannot fix an ambiguous part, a policy exclusion or missing stock.
            if (
                issue == "Damage"
                and part
                and not state["conflicts"]
                and photo.result != "unavailable"
                and all(c.passed for c in (receipt, component, coverage, stock))
            ):
                photo_request = photo_follow_up(claim, part, photo)
    if receipt.passed and issue != "Unclear" and not coverage.passed:
        refer.append("The claim falls outside the standard reporting window.")
    product = CATALOG[claim.product]
    options = []
    if part and not stock.passed:
        if not refer and not request:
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
) -> Finding:
    if claim.product not in CATALOG:
        return review_merchant_product(claim, invoice, today, photo)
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
            }
        )
    finding = result["finding"]
    if record_times:
        finding.report.timings_ms = result["timings"]
    return finding
