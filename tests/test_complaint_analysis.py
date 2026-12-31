"""Unit and regression tests for modular complaint and quantity analysis."""

from datetime import date, timedelta

import pytest

from server import catalog, investigation, invoice
from server.complaint_analysis import (
    analyze_quantities,
    classify_customer_intent,
    detect_recovery,
    interpret_complaint,
    normalize_text,
    parse_number,
    split_clauses,
)
from server.models import Claim, Photo

TODAY = date(2026, 12, 28)


def _investigate(sku: str, text: str, photo: Photo | None = None, order: str = "ORD-CA1"):
    inv = invoice.parse_invoice(
        f"Order ID: {order}\nSKU: {sku}\nDate: {(TODAY - timedelta(days=3)).isoformat()}",
        method="Text",
    )
    claim = Claim(customer="Buyer", order=order, product=sku, complaint=text)
    return investigation.investigate(
        claim, inv, photo or Photo(), TODAY, catalog.service_stock(), local_only=True
    )


@pytest.mark.parametrize(
    "token,expected",
    [
        ("0", 0),
        ("zero", 0),
        ("5", 5),
        ("five", 5),
        ("twelve", 12),
        ("dozen", 12),
        ("pair", 2),
        ("couple", 2),
        ("twenty", 20),
        ("chair", None),
    ],
)
def test_parse_number(token, expected):
    assert parse_number(token) == expected


@pytest.mark.parametrize(
    "sku,text",
    [
        ("AAR-01", "The bolts are missing. I don't want a replacement."),
        ("LYN-02", "The hardware kit was missing. I no longer need a replacement."),
        ("AAR-01", "The bolts were missing. I have them all now."),
        ("AAR-01", "The bolts were missing. They were in the box all along."),
        ("AAR-01", "The bolts are missing. I don't need replacements."),
        ("AAR-01", "The bolts are missing. Please close this case."),
        ("LYN-02", "The hardware kit was missing. I already have a replacement."),
        ("AAR-01", "The bolts are missing. I do not need a replacement."),
        ("AAR-01", "The bolts were missing. The problem is now resolved."),
        ("LYN-02", "The hardware kit was missing. It's been found."),
        ("AAR-01", "The bolts are missing. I don't need a replacement."),
        ("ELM-04", "Five shelf pins are missing."),
        ("ELM-04", "Only five of six shelf pins are missing."),
        ("ELM-04", "5 shelf pins are missing."),
    ],
)
def test_all_fourteen_confirmed_bugs_never_replace(sku, text):
    assert _investigate(sku, text).outcome == "refer"


def test_numeric_and_written_quantity_parity():
    for word, digit in [("two", "2"), ("three", "3"), ("five", "5"), ("six", "6")]:
        r_word = _investigate("ELM-04", f"{word.capitalize()} shelf pins are missing.")
        r_digit = _investigate("ELM-04", f"{digit} shelf pins are missing.")
        assert r_word.outcome == r_digit.outcome == "refer"
        assert r_word.part == r_digit.part == "ELM-HW-02"


@pytest.mark.parametrize(
    "sku,text,needs_photo,expected",
    [
        # Minimal pairs
        ("AAR-01", "The bolts are missing. I need a replacement.", False, "replace"),
        ("AAR-01", "The bolts are missing. I don't need a replacement.", False, "refer"),
        ("LYN-02", "The hardware kit was missing.", False, "replace"),
        ("LYN-02", "The hardware kit was missing but I found it.", False, "refer"),
        ("LYN-02", "The hardware kit is missing. I found an empty bag.", False, "replace"),
        (
            "LYN-02",
            "The hardware kit is missing. I found the missing hardware inside the bag.",
            False,
            "refer",
        ),
        ("AAR-01", "The bolts are missing. The issue is resolved.", False, "refer"),
        ("AAR-01", "The bolts are missing. The issue is not resolved.", False, "replace"),
        ("AAR-01", "The bolts are missing. Please close this case.", False, "refer"),
        ("AAR-01", "The bolts are missing. Please don't close this case.", False, "replace"),
        (
            "AAR-01",
            "The front left leg is broken. Everything else looks fine.",
            True,
            "replace",
        ),
        ("AAR-01", "The front left leg is fine. The packaging is broken.", True, "refer"),
        ("AAR-01", "The bolts are missing. I received a replacement.", False, "refer"),
        ("AAR-01", "The bolts are missing. I haven't received a replacement.", False, "replace"),
        (
            "AAR-01",
            "The bolts are missing. I don't want a replacement, I want a refund.",
            False,
            "refer",
        ),
        (
            "AAR-01",
            "The bolts are missing. I want a replacement, not a refund.",
            False,
            "replace",
        ),
        # Quantity & fraction cases
        ("AAR-01", "One bolt is missing. I received 7 out of 8 screws.", False, "replace"),
        ("AAR-01", "I received all eight screws.", False, "refer"),
        ("NOL-03", "The two-seater sofa arrived with one broken foot.", True, "replace"),
        ("ELM-04", "The middle shelf broke into two pieces.", True, "replace"),
        ("ELM-04", "The two middle shelves are broken.", True, "refer"),
        ("AAR-01", "One bolt is missing. Only 3/4 bolts were packed.", False, "replace"),
        # Mixed Hindi-English safely escalates when unsupported
        ("AAR-01", "Mera chair ka front leg toot gaya hai.", True, "refer"),
    ],
)
def test_minimal_pairs_quantities_and_multilingual_safety(sku, text, needs_photo, expected):
    photo = (
        Photo(result="damage", signal="break", comparison="similar", score=0.91)
        if needs_photo
        else Photo()
    )
    finding = _investigate(sku, text, photo)
    assert finding.outcome == expected, f"{text} -> {finding.outcome} ({finding.reasons})"


def test_order_ids_not_confused_with_quantities():
    assert (
        _investigate(
            "AAR-01",
            "For my order TEST-28 a washer is missing from the packet.",
            order="TEST-28",
        ).outcome
        == "replace"
    )
    assert (
        _investigate(
            "AAR-01",
            "Order ORD-55412 is missing one bolt.",
            order="ORD-55412",
        ).outcome
        == "replace"
    )


@pytest.mark.parametrize(
    "text",
    [
        "0 bolts are missing.",
        "The bolts are missing. I no longer want a replacement.",
        "The bolts are missing. I want my money back, not a replacement.",
        "The bolts were missing. Cancel it, please.",
        "The bolts were missing. All four have arrived now.",
        "The bolts are missing. I no longer require a replacement.",
        "The bolts are missing. I want a replacement. Actually, I changed my mind, please cancel it.",
        "The bolts are missing. There is no need for a replacement.",
        "The bolts were missing. My refund has been issued.",
        "The bolts were missing. No need to send another set.",
        "The bolts are missing. The replacement has already arrived.",
        "0 bolts missing.",
        "Missing bolts. Qty: 3.",
        "Missing bolts. Quantity missing: two.",
        "The bolts are missing. Please send a replacement for my other order only.",
    ],
)
def test_fifteen_confirmed_false_replacements_on_8fc2d20(text):
    assert _investigate("AAR-01", text).outcome == "refer", text


@pytest.mark.parametrize(
    "text,expected",
    [
        # Section 4 intent changes & fulfillment status
        ("The bolts are missing. I need a replacement. Actually, cancel it.", "refer"),
        (
            "I cancelled the request yesterday, but now I need the missing bolts.",
            "replace",
        ),
        ("The bolts are missing. I want a refund, not a replacement.", "refer"),
        ("The bolts are missing. I want a replacement, not a refund.", "replace"),
        ("The bolts were missing. The replacement arrived today.", "refer"),
        ("The bolts are missing. The replacement still hasn't arrived.", "refer"),
        ("The bolts were missing. I have already received my refund.", "refer"),
        ("The bolts are missing. I have not received my refund.", "refer"),
        (
            "The bolts are missing from order ORD-A1, but this complaint is for order ORD-B2.",
            "refer",
        ),
        ("The bolts are missing. Send it for my other order only.", "refer"),
        ("The bolts are missing. Please don't cancel my replacement.", "replace"),
        ("The bolts were missing. The problem is resolved.", "refer"),
        ("The bolts are missing. The problem is not resolved.", "replace"),
        # Section 5 quantity equivalence & edge cases
        ("Zero bolts are missing.", "refer"),
        ("0 bolts are missing.", "refer"),
        ("Missing bolts: 0.", "refer"),
        ("Missing quantity is zero.", "refer"),
        ("Missing bolts. Qty: 3.", "refer"),
        ("Missing bolts. Quantity missing: three.", "refer"),
        ("Three bolts are missing.", "refer"),
        ("3 bolts are missing.", "refer"),
        ("One bolt is missing. Only three of four bolts were packed.", "replace"),
        ("Only three of four bolts are missing.", "refer"),
        ("I received all four bolts.", "refer"),
        ("I ordered four bolts, received four, and none are missing.", "refer"),
        ("I ordered four bolts but received five.", "refer"),
        ("One bolt is missing from a set of four.", "replace"),
        # Section 11 preservation controls
        ("The bolts are missing. I want a replacement.", "replace"),
        ("One bolt is missing. Please do not close this case.", "replace"),
        ("The bolts are missing. The issue is not resolved.", "replace"),
        ("One bolt is missing. I need a replacement, not a refund.", "replace"),
        ("The bolts are missing. I don't want a refund. Please send a replacement.", "replace"),
        ("One bolt is missing. I received three out of four bolts.", "replace"),
        ("One bolt is missing. Please send me a replacement.", "replace"),
        ("One bolt is missing. I received 3/4 bolts.", "replace"),
    ],
)
def test_intent_changes_quantity_equivalence_and_controls(text, expected):
    assert _investigate("AAR-01", text).outcome == expected, text


def test_found_missing_part_but_damaged_evaluates_damage():
    photo = Photo(result="damage", signal="break", comparison="similar", score=0.91)
    finding = _investigate(
        "AAR-01",
        "I found the missing front left leg, but it is broken.",
        photo=photo,
    )
    assert finding.issue == "Damage"
    assert finding.part == "AAR-FL-01"
    assert finding.outcome == "replace"


def test_structured_interpretation_fields():
    parsed = interpret_complaint(
        "The hardware kit was missing. It's been found.",
        list(catalog.CATALOG["LYN-02"].parts),
    )
    assert parsed.issue_type == "Missing part"
    assert parsed.recovery_status == "recovered"
    assert parsed.issue_status == "recovered"

    refund = classify_customer_intent(
        split_clauses(normalize_text("I don't want a replacement, I want a refund."))
    )
    assert refund == ("request_refund", "refund")

    qty = analyze_quantities(
        normalize_text("I received 7 out of 8 screws."), issue_type="Missing part"
    )
    assert qty.expected == 8 and qty.received == 7 and qty.missing == 1

    rec = detect_recovery(split_clauses(normalize_text("It's been found.")), has_damage=False)
    assert rec == "recovered"
