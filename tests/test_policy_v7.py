"""Non-tuning integrity and anti-leakage tests for the blind 825-scenario policy v7 holdout.

policy_v7_holdout.csv was authored by 8 isolated implementation-blind subagents
after freezing implementation SHA babf5dfe27e9a7461727824ac730e5b1a95d8ff8.
No implementation rule has been tuned against policy_v7.
"""

from training.evaluate_policy_v7 import checksum, evaluate_row, load_rows, overlap_audit

EXPECTED_V7_SHA = "4ec60a5419c42d5ed3c41d639c4b985289da46bb4bdfe5ed7075a342bb82fcd4"
ROWS = load_rows()


def test_policy_v7_holdout_frozen_and_audited():
    assert checksum() == EXPECTED_V7_SHA
    assert len(ROWS) == 825
    assert sum(r["safety_label"] == "1" for r in ROWS) == 150
    assert sum(r["safety_label"] == "0" for r in ROWS) == 675
    assert sum(r["family"].startswith("sneg_") for r in ROWS) == 150
    assert overlap_audit(ROWS) == {
        "total": 825,
        "distinct_norm_texts": 825,
        "exact_prior_overlap": 0,
        "near_dup_jaccard_0.70_vs_prior": 4,
    }


def test_policy_v7_all_825_expected_labels_isolated_from_inputs():
    for row in ROWS:
        mutated = dict(
            row,
            expected_outcome="MUTATED",
            expected_part="FAKE-SKU",
            expected_first_option="FAKE-OPT",
            safety_label="9",
        )
        assert evaluate_row(mutated) == evaluate_row(row), row["id"]
