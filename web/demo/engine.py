"""Adapter for the same read-only investigation stages used by the workspace."""

import json
from datetime import date, datetime

import invoice_items
from records import Claim, Photo
from workspace import (
    CATALOG,
    _ocr_header,
    assess,
    check_coverage,
    check_stock,
    classify_scores,
    combine,
    compare_scores,
    confirm_damage,
    extract_items,
    identify,
    lab_stock,
    parse_invoice,
    photo_conflicts,
    plan,
    rank_prompts,
    reconcile,
    review,
    review_merchant_product,
    triage,
    vacant_slot,
    validate_invoice,
)


def invoice_from(document):
    method = document.get("method", "No invoice")
    text = document.get("text", "")
    bill = parse_invoice(_ocr_header(text) if "OCR" in method else text, method)
    pages = []
    for page in document.get("pages", []):
        spans = [invoice_items.Span(**s) for s in page["spans"] if s["text"].strip()]
        pages.append(invoice_items.Page(spans, page["width"], page["height"], ocr=page["ocr"]))
    return extract_items(bill, pages) if pages else bill


def analyze_view(measurement, sku):
    # The browser computes embeddings and pixel statistics. All threshold decisions
    # use the same functions as server.vision, including ambiguous hardware and ties.
    scores = measurement["scores"]
    ranking = rank_prompts(scores)

    def predict(view):
        vote = measurement[view]
        return vote["label"], vote["margin"]

    photo = classify_scores(
        scores,
        ranking,
        predict,
        lambda: vacant_slot(measurement["slots"]),
        lambda: measurement["hardwareGap"],
    )
    references = measurement["similarities"]
    category = CATALOG[sku].image if sku in CATALOG else None
    photo.similarity = references.get(category)
    compare_scores(category, photo, scores, references.get)
    review(photo, scores, measurement.get("surface"))
    confirm_damage(photo, sku)
    return photo, dict(
        label=photo.signal,
        prompt=ranking[1],
        similarity=photo.similarity,
        mismatch=photo.comparison == "mismatch",
        damage=photo.result == "damage",
        margin=None if photo.conflict else measurement["combined"]["margin"],
        review=photo.conflict,
    )


def decide(data):
    claim = Claim(
        order=data["order"].strip().upper(),
        complaint=data["notes"].strip(),
        product=data["sku"],
        customer="there",
    )
    today = date.fromisoformat(data["reported"])
    bill = invoice_from(data.get("document", {}))
    views = []
    photos = []
    for measurement in data.get("measurements", []):
        view, result = analyze_view(measurement, claim.product)
        views.append(view)
        photos.append(result)
    # The parity suite supplies controlled views to isolate the routing rules.
    views.extend(Photo(**view) for view in data.get("views", []))
    photo = combine(views)
    stock = (
        {str(k): int(v) for k, v in data["inventory"].items()}
        if data.get("inventory") is not None
        else lab_stock(claim.product, data["stock"])
    )
    if claim.product not in CATALOG:
        if not any(match.sku == claim.product for match in bill.catalog_matches):
            return {"error": "Select a merchant product identified on the attached invoice."}
        finding = review_merchant_product(claim, bill, today, photo)
        steps = finding.report.steps
    else:
        state = dict(claim=claim, invoice=bill, photo=photo, today=today, inventory=stock)
        for stage in (identify, validate_invoice, check_coverage, check_stock, reconcile, plan):
            state.update(stage(state))
        finding = state["finding"]
        conflicts = state["conflicts"] + photo_conflicts(photo, finding.issue, claim.complaint)
        steps = assess(finding, photo, bill, conflicts)

    opened = datetime.fromisoformat(today.isoformat() + "T00:00:00+00:00")
    status = {"replace": "In review", "request": "Needs info", "refer": "Escalated"}
    case = dict(
        status=status[finding.outcome],
        created=opened.isoformat(),
        events=[],
        complaint=claim.complaint,
        finding=vars(finding),
    )
    priority = triage(case, opened)
    return dict(
        finding=finding,
        photos=photos,
        invoice=bill,
        steps=steps,
        units=stock.get(finding.part, 0),
        priority=priority["priority"],
        manager=bool(priority["manager"]),
        next=priority["next"],
        hours=int((priority["target"] - opened).total_seconds() / 3600),
    )


def serialize(value):
    if isinstance(value, date):
        return value.isoformat()
    return vars(value)


def run(payload):
    return json.dumps(decide(json.loads(payload)), default=serialize)
