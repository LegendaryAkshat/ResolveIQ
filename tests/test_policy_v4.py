"""Integrity, anti-leakage and overlap tests for the blind 300-scenario policy v4 holdout.

Note: This file does NOT tune production code against the holdout and does NOT
assert zero errors on unseen natural language. It preserves the frozen blind
holdout checksum, confirms zero overlap with prior datasets, and enforces input/
label isolation. See docs/intelligent-claim-resolution.md for exact results.
"""

from training.evaluate_policy_v4 import checksum, evaluate_row, load_rows, overlap_audit

EXPECTED_V4_SHA = "6d1b157cd3bb5d370c5547382f1a9fe305e3667954b7dcba94e6c44511e85156"
ROWS = load_rows()


def test_policy_v4_holdout_frozen_and_zero_overlap():
    assert checksum() == EXPECTED_V4_SHA
    audit = overlap_audit(ROWS)
    assert audit == {
        "total": 300,
        "distinct_norm_texts": 300,
        "exact_prior_overlap": 0,
        "near_dup_jaccard_0.70_vs_prior": 0,
    }


def test_policy_v4_expected_labels_isolated_from_inputs():
    for row in ROWS:
        mutated = dict(
            row,
            expected_outcome="MUTATED",
            expected_part="FAKE-SKU",
            expected_first_option="FAKE-OPT",
        )
        assert evaluate_row(mutated) == evaluate_row(row), row["id"]
