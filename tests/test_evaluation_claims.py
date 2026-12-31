"""Pytest wrapper for the independent 240-scenario policy evaluation suite."""

import pytest

from training.evaluate_fresh_claims import evaluate_row, load_rows

ROWS = load_rows()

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


def test_expected_labels_cannot_affect_inputs_or_predictions():
    """Prove evaluation inputs and engine outputs are strictly isolated from expected_*."""
    for row in ROWS:
        mutated = dict(
            row,
            expected_outcome="MUTATED",
            expected_part="FAKE-SKU",
            expected_first_option="FAKE-OPT",
            expected_flag="MUTATED_FLAG",
        )
        assert evaluate_row(mutated) == evaluate_row(row), f"Label leak on {row['id']}"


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
    assert unsafe == []
