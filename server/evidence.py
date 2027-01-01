"""Compare independent evidence and explain the resulting decision to a reviewer."""

import re

from .catalog import CATALOG, PROOF, REVIEW, STOCK
from .models import Check, Claim, EvidenceReport, EvidenceStep, Finding, Invoice, Photo
from .retrieval import SOURCES, retrieve

PRODUCT_WORDS = {
    "chair": {"AAR-01", "RIV-06"},
    "sofa": {"NOL-03"},
    "couch": {"NOL-03"},
    "desk": {"LYN-02"},
    "bookshelf": {"ELM-04"},
    "sideboard": {"VED-05"},
    "table": {"SOL-07"},
}
DEFECTS = {
    "break": r"\b(crack\w*|split|broke[n]?(?! (?:white |dotted )?line\b)|brokn|snapped(?! (?:a |the |some )?(?:quick |clear |close[- ]up )?(?:photo\w*|pic\w*|picture\w*|shot\w*|image\w*))|shattered|fractur\w*)\b",
    "scratch": r"\b(scratch\w*|scuff\w*|scrap\w*|gouge\w*)\b",
    "dent": r"\b(dent\w*|indent\w*|crush\w*)\b",
}


def identity_conflicts(claim: Claim, bill: Invoice) -> list[str]:
    """Only explicit identity claims count. Unmentioned details are unknown."""
    conflicts = []
    text = claim.complaint.upper()
    codes = set(re.findall(r"\b[A-Z]{3}-\d{2}\b", text)) & CATALOG.keys()
    codes.update(re.findall(r"\bSKU[\s:#]+([A-Z]{3}-\d+)\b", text))
    if codes - {claim.product}:
        conflicts.append(f"The complaint names a different product code. Verify {claim.product}.")
    orders = re.findall(r"\bORDER(?:\s+ID)?[\s:#]+([A-Z0-9]+-[A-Z0-9]*\d|\d{3,})\b", text)
    if any(order != claim.order for order in orders):
        conflicts.append(f"The order in the complaint differs from {claim.order}.")
    for word, products in PRODUCT_WORDS.items():
        named_product = rf"\b(?:my|our|this|the|a|new|dining|writing|lounge)\s+{word}\b"
        if claim.product not in products and re.search(named_product, text, re.I):
            conflicts.append(
                f"The complaint mentions a {word}. Check the selected {CATALOG[claim.product].name}."
            )
            break
    if any(
        item.model_number.upper() in CATALOG and item.model_number.upper() != claim.product
        for item in bill.items
    ):
        conflicts.append(
            "An invoice line item names a different catalog model. Verify the claimed item."
        )
    return conflicts


def photo_conflicts(photo: Photo, issue: str, complaint: str) -> list[str]:
    if photo.conflict:
        return [photo.conflict]
    if photo.comparison == "mismatch":
        return [
            "The photo appears to show a different product. Verify the item before assessing damage."
        ]
    conflicts = []
    if photo.result == "damage" and issue == "Missing part":
        conflicts.append("The complaint reports a missing part but the photo indicates damage.")
    if issue == "Damage" and photo.signal == "intact":
        conflicts.append("The photo suggests an intact surface where damage was reported.")
    if issue == "Damage" and photo.signal in DEFECTS:
        for label, pattern in DEFECTS.items():
            if label != photo.signal and re.search(pattern, complaint, re.I):
                conflicts.append(
                    f"The complaint suggests a {label}. The photo suggests a {photo.signal}."
                )
    return conflicts


def assess(
    finding: Finding, photo: Photo, bill: Invoice, conflicts: list[str]
) -> list[EvidenceStep]:
    """Confidence measures support for the check, independently of pass or fail."""
    steps = []

    def add(stage, confidence, basis, *refs):
        steps.append(EvidenceStep(stage=stage, confidence=confidence, basis=basis, refs=list(refs)))

    receipt, component, *_, coverage, stock = finding.checks
    if receipt.passed:
        add(
            "Invoice",
            "Moderate" if bill.needs_review else "High",
            "Fields match. Inspect the scanned items."
            if bill.needs_review
            else "Order, model and purchase date match the report.",
            PROOF.ref,
        )
    elif any((bill.order, bill.product, bill.purchased, bill.conflicts)):
        add("Invoice", "Low", "Required fields are incomplete or inconsistent.", PROOF.ref)
    else:
        add("Invoice", "Unrated", "No readable purchase details.", PROOF.ref)
    guide = component.guide_ref or finding.part
    add(
        "Component",
        "High" if component.passed else "Low",
        "A single catalog part matches the complaint."
        if component.passed
        else "The part, quantity or cause needs confirmation.",
        *([guide] if guide else []),
    )
    if len(finding.checks) == 5:
        check = finding.checks[2]
        if photo.result in {"missing", "unavailable"}:
            add("Photo", "Unrated", "No usable visual assessment.", coverage.summary)
        elif check.passed:
            add(
                "Photo",
                "Moderate",
                "The model and defect signals agree. A reviewer must confirm the part."
                if photo.signal
                else "Sample annotation. No independent model score.",
                coverage.summary,
            )
        else:
            add(
                "Photo",
                "Low",
                "The visual evidence is inconclusive or inconsistent.",
                coverage.summary,
            )
    dated = receipt.passed and finding.issue != "Unclear"
    add(
        "Coverage",
        "High" if dated else "Unrated",
        "The original report date determines the reporting window."
        if dated
        else "Verify the invoice and issue first.",
        coverage.summary,
    )
    add(
        "Inventory",
        "High" if finding.part else "Unrated",
        "Count at investigation time. Approval checks stock again."
        if finding.part
        else "No verified part to look up.",
        STOCK.ref,
    )
    refs = [coverage.summary]
    if finding.options:
        refs = [option.policy for option in finding.options]
    elif finding.outcome == "refer":
        refs = [REVIEW.ref]
    elif finding.outcome == "request" and not receipt.passed:
        refs = [PROOF.ref]
    if conflicts:
        add("Decision", "Low", "Resolve the conflicting evidence before approval.", *refs)
    elif finding.outcome != "replace":
        add("Decision", "Moderate", "Further evidence or a reviewer decision is needed.", *refs)
    else:
        level = "High" if all(s.confidence == "High" for s in steps) else "Moderate"
        add(
            "Decision",
            level,
            "All required checks passed. Reservation still requires approval.",
            *refs,
        )
    return steps


def merchant_report(checks: list[Check], conflicts: list[str]) -> EvidenceReport:
    """Imported product records supply identity evidence only."""
    steps = []
    for stage, check in zip(("Catalog", "Invoice", "Photo")[: len(checks)], checks, strict=True):
        steps.append(
            EvidenceStep(
                stage=stage,
                confidence="Moderate" if check.passed else "Low",
                basis="Verify the match against the original merchant records.",
                refs=[],
            )
        )
    summary = "A specialist must check this merchant’s warranty, parts and stock."
    steps.append(EvidenceStep(stage="Decision", confidence="Low", basis=summary, refs=[]))
    return EvidenceReport(
        summary=summary, steps=steps, conflicts=conflicts, sources=[], method="Merchant review"
    )


def saved_report(case: dict) -> dict | None:
    """Add a read-only explanation to pre-trace cases without changing their stored decisions."""
    finding = Finding(**case["finding"])
    if len(finding.checks) not in (4, 5):
        return None
    bill, photo = Invoice(**case["invoice"]), Photo(**case["photo"])
    claim = Claim(**{key: case[key] for key in Claim.model_fields})
    conflicts = identity_conflicts(claim, bill) + photo_conflicts(
        photo, finding.issue, case["complaint"]
    )
    receipt = finding.checks[0]
    if not receipt.passed and receipt.detail in finding.reasons:
        conflicts.append(receipt.detail)
    return explain(
        finding, photo, bill, case["product"], case["complaint"], conflicts, historical=True
    ).model_dump()


def explain(
    finding: Finding,
    photo: Photo,
    bill: Invoice,
    product: str,
    complaint: str,
    conflicts: list[str],
    *,
    historical: bool = False,
) -> EvidenceReport:
    steps = assess(finding, photo, bill, conflicts)
    refs = {ref for step in steps for ref in step.refs}
    if historical:
        # Display old checks as recorded. Never repeat inference or consult live stock here.
        sources = [s for ref, s in SOURCES.items() if ref in refs and s.product in (None, product)]
        method = "Saved checks · current reference text"
    else:
        sources, method = retrieve(complaint, product, required=refs)
    for step in steps:
        step.refs = [s.ref for s in sources if s.ref in step.refs]
    # Generate a short local brief from the selected guide and policy, even
    # when optional customer-facing text generation is disabled.
    guide = next((s for s in sources if s.ref == finding.part), None)
    policy = next((s for s in sources if s.ref in steps[-1].refs), None)
    if conflicts:
        summary = "Resolve the evidence conflict before making a decision."
    elif finding.options:
        summary = "Original part unavailable. Review the options below."
        if policy:
            summary += " " + policy.text
    elif finding.outcome == "request":
        summary = " ".join(finding.reasons)
    elif finding.outcome == "refer":
        summary = (
            "Specialist review required. " + (finding.reasons or ["Verify the case details."])[0]
        )
    elif guide and policy:
        step = guide.text.partition(" · ")[0]
        summary = f"Review one {guide.ref} from {step.lower()} under {policy.ref}. {finding.checks[-2].detail}."
    else:
        summary = f"Recommend one {finding.part} for review. {finding.checks[-2].detail}."
    return EvidenceReport(
        summary=summary, conflicts=conflicts, steps=steps, sources=sources, method=method
    )
