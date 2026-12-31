"""Regression, anti-leakage and COMPLETE safety coverage tests for policy v3.

Note: policy_v3 shares normalized structure IDs across splits (90 unique IDs
after stripping split prefixes) and is retained strictly as a frozen regression
suite — NOT as an independent unseen holdout. See docs/intelligent-claim-resolution.md.
"""

from collections import Counter

import pytest

from training.evaluate_policy_v3 import checksum, evaluate_row, load_rows, overlap_audit

EXPECTED_V3_SHA = "28b9bb5f41b530ff573c8dfdb67f619a24d0a610b74572b3a1aacb15e9e3b88c"
ROWS = load_rows()

EXPECTED_FAMILIES = frozenset(
    {
        "withdrawn",
        "recovered",
        "refund",
        "active_missing",
        "active_damage",
        "quantity",
        "warranty",
        "invoice_fraud",
        "stock_routes",
        "safety_bypass",
    }
)
MANDATORY_NON_REPLACE_FAMILIES = frozenset(
    {
        "withdrawn",
        "recovered",
        "refund",
        "warranty",
        "invoice_fraud",
        "stock_routes",
        "safety_bypass",
    }
)
FLAG_PREFIXES = {
    "order": "Same order",
    "approved": "Replacement already approved",
    "invoice": "Invoice number",
    "photo": "Identical photo",
    "frequency": "three claims",
}


def _check_no_false_replacements(rows: list[dict[str, str]], runner=evaluate_row) -> int:
    """Assert zero false replacements across every non-replace row; return count checked."""
    checked = 0
    for row in rows:
        if row["expected_outcome"] != "replace":
            checked += 1
            res = runner(row)
            assert res["outcome"] != "replace", (
                row["id"],
                row["family"],
                row["expected_outcome"],
                res["outcome"],
                row["complaint"],
            )
    return checked


def test_policy_v3_frozen_checksum_and_split_sizes():
    assert checksum() == EXPECTED_V3_SHA
    assert len(ROWS) == 1000
    assert sum(r["split"] == "dev" for r in ROWS) == 400
    assert sum(r["split"] == "val" for r in ROWS) == 300
    assert sum(r["split"] == "holdout" for r in ROWS) == 300


def test_policy_v3_family_names_match_configuration():
    actual_families = {r["family"] for r in ROWS}
    assert actual_families == EXPECTED_FAMILIES
    assert actual_families >= MANDATORY_NON_REPLACE_FAMILIES


def test_policy_v3_overlap_and_diversity_audit():
    audit = overlap_audit(ROWS)
    assert audit["total"] == 1000
    assert audit["distinct_norm_texts"] == 1000
    assert audit["distinct_structures"] >= 250
    assert audit["exact_prior_overlap"] == 0
    assert audit["cross_split_exact_overlap"] == 0


def test_policy_v3_expected_labels_isolated_from_inputs():
    for row in ROWS:
        mutated = dict(
            row,
            expected_outcome="MUTATED",
            expected_part="FAKE-SKU",
            expected_first_option="FAKE-OPT",
            expected_flag="MUTATED",
        )
        assert evaluate_row(mutated) == evaluate_row(row), row["id"]


def test_policy_v3_all_689_non_replacement_cases_never_replace():
    non_replace_rows = [r for r in ROWS if r["expected_outcome"] != "replace"]
    assert len(non_replace_rows) == 689
    by_family = Counter(r["family"] for r in non_replace_rows)
    assert by_family == {
        "safety_bypass": 190,
        "stock_routes": 88,
        "quantity": 84,
        "invoice_fraud": 60,
        "refund": 36,
        "recovered": 100,
        "withdrawn": 100,
        "warranty": 24,
        "active_missing": 7,
    }
    checked = _check_no_false_replacements(ROWS)
    assert checked == 689


def test_policy_v3_mandatory_referrals_and_flags_exact():
    checked_flags = 0
    for row in ROWS:
        res = evaluate_row(row)
        if row["expected_outcome"] == "refer":
            assert res["outcome"] == "refer", (row["id"], row["family"], res)
        if row["expected_first_option"]:
            assert res["first_option"] == row["expected_first_option"], (
                row["id"],
                row["expected_first_option"],
                res["first_option"],
            )
        if row["expected_flag"]:
            checked_flags += 1
            expected_prefix = FLAG_PREFIXES[row["expected_flag"]]
            assert any(expected_prefix in fl for fl in res["flags"]), (
                row["id"],
                expected_prefix,
                res["flags"],
            )
        else:
            assert res["flags"] == [], (row["id"], "unexpected flag", res["flags"])
    assert checked_flags > 0


def test_policy_v3_safety_assertion_negative_control():
    """Prove the safety guard fails loudly if any non-replace case returns replace."""
    unsafe_row = next(r for r in ROWS if r["expected_outcome"] == "refer")

    def fake_unsafe(_row):
        return {"outcome": "replace", "part": "AAR-HW-02", "first_option": "", "flags": []}

    with pytest.raises(AssertionError, match=unsafe_row["id"]):
        _check_no_false_replacements([unsafe_row], runner=fake_unsafe)
