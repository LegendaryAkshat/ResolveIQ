"""Minimal pairs for physical hazards and uncertain customer evidence."""

import re
from types import SimpleNamespace

import pytest

from server.browser_rules import source
from server.safety import assess_safety
from training.evaluate_policy_v9 import evaluate_row


@pytest.mark.parametrize(
    ("text", "hazard"),
    [
        ("I broke my arm.", True),
        ("My son fractured his left wrist.", True),
        ("The chair leg fractured during assembly.", False),
        ("A carton fell out of the shipping box.", False),
        ("It was a crash course in assembly.", False),
        ("Nobody was hurt but a toolbox plummeted past the bed.", True),
        ("No one was hurt and no fingers were pinched.", False),
    ],
)
def test_hazard_context(text, hazard):
    assert assess_safety(text).flagged is hazard


def test_rule_export_preserves_long_grouped_patterns():
    patterns = (re.compile("x" * 350, re.I),)
    code = source(SimpleNamespace(patterns=patterns), "patterns")
    compile(code, "workspace.py", "exec")
    assert patterns[0].pattern in code


@pytest.mark.parametrize(
    ("text", "photo", "expected"),
    [
        ("My hardware kit pouch came empty.", "none", "replace"),
        ("The hardware kit pouch was not empty.", "none", "refer"),
        ("My hardware kit pouch came empty. I found the kit later.", "none", "refer"),
        ("The front leg is cracked.", "blurry", "request"),
        ("The front leg is cracked.", "mismatch", "refer"),
        ("The front leg is cracked and I broke my wrist.", "blurry", "refer"),
        ("The front leg is cracked. Please issue a voucher.", "break", "refer"),
        ("Two front legs are cracked.", "blurry", "refer"),
        ("The front leg has several deep scratches.", "scratch", "replace"),
    ],
)
def test_evidence_context(text, photo, expected):
    row = dict(
        id="ORD-82944",
        family="context",
        sku="AAR-01",
        complaint=text,
        age_days="3",
        invoice="valid",
        photo=photo,
        stock="in_stock",
        stock_sku="",
    )
    actual = evaluate_row(row, skip_semantic=True)
    assert actual["outcome"] == expected
    assert actual["options_count"] == 0
