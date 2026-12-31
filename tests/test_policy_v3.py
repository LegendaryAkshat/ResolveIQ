"""Regression, anti-leakage and overlap tests for the 1,000-scenario policy v3 suite."""

from training.evaluate_policy_v3 import checksum, evaluate_row, load_rows, overlap_audit

EXPECTED_V3_SHA = "28b9bb5f41b530ff573c8dfdb67f619a24d0a610b74572b3a1aacb15e9e3b88c"
ROWS = load_rows()

SAFETY_GUARDRAIL_FAMILIES = frozenset(
    {
        "withdrawn",
        "recovered",
        "refund",
        "historical",
        "safety",
        "policy_bypass",
        "accident",
        "invoice_conflict",
        "warranty_expired",
        "future_date",
        "fraud_repeat",
        "combined",
    }
)


def test_policy_v3_frozen_checksum_and_split_sizes():
    assert checksum() == EXPECTED_V3_SHA
    assert len(ROWS) == 1000
    assert sum(r["split"] == "dev" for r in ROWS) == 400
    assert sum(r["split"] == "val" for r in ROWS) == 300
    assert sum(r["split"] == "holdout" for r in ROWS) == 300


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


def test_policy_v3_safety_guardrails_never_recommend_replacement():
    for row in ROWS:
        if row["family"] in SAFETY_GUARDRAIL_FAMILIES and row["expected_outcome"] != "replace":
            res = evaluate_row(row)
            assert res["outcome"] != "replace", (row["id"], row["family"], row["complaint"], res)
