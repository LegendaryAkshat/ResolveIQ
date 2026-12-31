"""Non-tuning integrity and anti-leakage tests for the blind 600-scenario policy v6 holdout.

policy_v6_holdout.csv was authored by 6 isolated implementation-blind subagents
after freezing implementation SHA ef2df9bce3b72d0fd8a559c762b4c437cb0eaf41.
No implementation rule has been tuned against policy_v6.
"""

from training.evaluate_policy_v6 import checksum, evaluate_row, load_rows, overlap_audit

EXPECTED_V6_SHA = "2097462b29637d91668cea3f51b5a2d263456df0f87c16bcf65c0fe7fca76848"
ROWS = load_rows()


def test_policy_v6_holdout_frozen_and_audited():
    assert checksum() == EXPECTED_V6_SHA
    assert len(ROWS) == 600
    assert sum(r["safety_label"] == "1" for r in ROWS) == 100
    assert sum(r["safety_label"] == "0" for r in ROWS) == 500
    assert overlap_audit(ROWS) == {
        "total": 600,
        "distinct_norm_texts": 600,
        "exact_prior_overlap": 0,
        "near_dup_jaccard_0.70_vs_prior": 2,
    }


def test_policy_v6_all_600_expected_labels_isolated_from_inputs():
    for row in ROWS:
        mutated = dict(
            row,
            expected_outcome="MUTATED",
            expected_part="FAKE-SKU",
            expected_first_option="FAKE-OPT",
            safety_label="9",
        )
        assert evaluate_row(mutated) == evaluate_row(row), row["id"]
