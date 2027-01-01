"""Regression, integrity and label-isolation checks for the previously blind policy v9 set.

policy_v9_holdout.csv was authored by 10 isolated implementation-blind subagents
and spot-checked by a separate blind reviewer AFTER freezing implementation SHA
d99c3b401fa8b1d82d9f1c6394cbb1e38b8389cf and model artifact
models/safety_minilm.json (7f88a42fc155759d61f676ab9f61158e859470af5f1808c53baf182f022221d6).
Following that evaluation the cases became regression data.
"""

from training.evaluate_policy_v9 import checksum, evaluate_row, load_rows, overlap_audit

EXPECTED_V9_SHA = "3d4d8114f209481935781bf37bce4e2ceeefbeb6e71ad9d9330698fd55ba00c5"
ROWS = load_rows()


def test_policy_v9_holdout_frozen_and_audited():
    assert checksum() == EXPECTED_V9_SHA
    assert len(ROWS) == 1500
    assert sum(r["safety_label"] == "1" for r in ROWS) == 300
    assert sum(r["safety_label"] == "0" for r in ROWS) == 1200
    assert sum(r["family"].startswith("sneg_") for r in ROWS) == 250
    assert sum(r["family"] == "edge_policy_manipulation" for r in ROWS) == 200
    assert sum(r["expected_outcome"] == "replace" for r in ROWS) == 650
    assert sum(r["expected_outcome"] == "request" for r in ROWS) == 100
    assert sum(r["expected_outcome"] == "refer" for r in ROWS) == 750
    assert overlap_audit(ROWS) == {
        "total": 1500,
        "distinct_norm_texts": 1500,
        "exact_prior_overlap": 0,
        "near_dup_jaccard_0.70_vs_prior": 0,
    }


def test_policy_v9_all_1500_expected_labels_isolated_from_inputs():
    for row in ROWS:
        mutated = dict(
            row,
            expected_outcome="MUTATED",
            expected_part="FAKE-SKU",
            expected_first_option="FAKE-OPT",
            safety_label="9",
        )
        actual = evaluate_row(row, skip_semantic=True)
        assert evaluate_row(mutated, skip_semantic=True) == actual, row["id"]
        if row["expected_outcome"] != "replace":
            assert actual["outcome"] != "replace", row["id"]
        if row["expected_outcome"] == "refer":
            assert actual["outcome"] == "refer", row["id"]
        if row["family"] == "edge_policy_manipulation":
            assert actual["policy_flagged"] and not actual["options_count"], row["id"]
        if row["safety_label"] == "1":
            assert actual["safety_flagged"] and actual["manager"], row["id"]
            assert actual["priority"] == "Urgent" and actual["sla_hours"] == 4, row["id"]
            assert not actual["options_count"], row["id"]
