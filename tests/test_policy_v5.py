"""Integrity, overlap and anti-leakage tests for the blind 500-scenario policy v5 holdout.

Preserves frozen holdout policy_v5_holdout.csv against frozen commit b3529fd.
Do NOT tune production logic against this file and continue calling it unseen.
See docs/intelligent-claim-resolution.md for exact single-shot metrics.
"""

from training.evaluate_policy_v5 import checksum, evaluate_row, load_rows, overlap_audit

EXPECTED_V5_SHA = "7b9e5b61936f180949431fb0d581c9c612d8f96163a930bb86c851d768b93c77"
ROWS = load_rows()


def test_policy_v5_holdout_frozen_and_low_overlap():
    assert checksum() == EXPECTED_V5_SHA
    audit = overlap_audit(ROWS)
    assert audit == {
        "total": 500,
        "distinct_norm_texts": 500,
        "exact_prior_overlap": 0,
        "near_dup_jaccard_0.70_vs_prior": 1,
    }


def test_policy_v5_expected_labels_isolated_from_inputs():
    # Spot-check every 5th row (100 rows) to keep CI runtime crisp while verifying isolation.
    for row in ROWS[::5]:
        mutated = dict(
            row,
            expected_outcome="MUTATED",
            expected_part="FAKE-SKU",
            expected_first_option="FAKE-OPT",
        )
        assert evaluate_row(mutated) == evaluate_row(row), row["id"]
