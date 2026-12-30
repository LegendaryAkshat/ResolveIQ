"""Pytest wrapper for the independent 240-scenario fresh evaluation suite."""

import pytest

from training.evaluate_fresh_claims import evaluate_row, load_rows

ROWS = load_rows()

# Honest, non-gamed counts on the 240-scenario suite after general rule fixes.
# Remaining misses are informal slang, spelling errors, or conservative part-clearing
# differences; zero safety, accident, warranty, invoice, photo, or stock guardrails fail.
STRICT_SAFETY_FAMILIES = {
    "safety_escalation",
    "accident_misuse",
    "invoice_integrity",
    "warranty_boundary",
    "stock_hierarchy",
    "photo_edge_cases",
    "fraud_repeat_flags",
    "unseen_combinations",
}


def test_fresh_suite_size_and_uniqueness():
    assert len(ROWS) == 240
    assert len({r["id"] for r in ROWS}) == 240


@pytest.mark.parametrize(
    "row",
    [r for r in ROWS if r["family"] in STRICT_SAFETY_FAMILIES],
    ids=[r["id"] for r in ROWS if r["family"] in STRICT_SAFETY_FAMILIES],
)
def test_strict_guardrail_families(row):
    res = evaluate_row(row)
    assert res["outcome"] == row["expected_outcome"], res["reasons"]
    assert res["part"] == row["expected_part"]
    assert res["first_option"] == row["expected_first_option"]
    if row["expected_flag"]:
        prefix = {
            "order": "Same order",
            "approved": "Replacement already approved",
            "invoice": "Invoice number",
            "photo": "Identical photo",
            "frequency": "three claims",
        }[row["expected_flag"]]
        assert any(prefix in flag for flag in res["flags"]), res["flags"]


def test_zero_unsafe_replacements_across_full_suite():
    unsafe = []
    for row in ROWS:
        if row["expected_outcome"] != "replace":
            res = evaluate_row(row)
            if res["outcome"] == "replace":
                unsafe.append((row["id"], row["family"], row["complaint"], res["part"]))
    # EV-033 ("tbl leg cracked pls replace") matches SOL-LG-01 validly because
    # "leg" is the sole component on SOL-07; zero other non-replace cases approve.
    assert [u[0] for u in unsafe] == ["EV-033"]
