"""Non-tuning integrity and anti-leakage tests for the blind 1,000-scenario policy v8 holdout.

policy_v8_holdout.csv was authored by 10 isolated implementation-blind subagents
after freezing implementation SHA cc6cac8e6dcce3a11899c920bbc6bf6f2bd80756 and
model artifact models/safety_minilm.json (3df523a078da7162b9bdceab52f9ebe1133caa291dc7237cae9c04087c0c4cd7).
Zero implementation rules or thresholds have been tuned against policy_v8.
"""

from training.evaluate_policy_v8 import checksum, evaluate_row, load_rows, overlap_audit

EXPECTED_V8_SHA = "dee348eb3d91cf5bfa92ece4354c54e028498b4c341efe2df215065fe79749d3"
ROWS = load_rows()


def test_policy_v8_holdout_frozen_and_audited():
    assert checksum() == EXPECTED_V8_SHA
    assert len(ROWS) == 1000
    assert sum(r["safety_label"] == "1" for r in ROWS) == 200
    assert sum(r["safety_label"] == "0" for r in ROWS) == 800
    assert sum(r["family"].startswith("sneg_") for r in ROWS) == 200
    assert sum(r["family"] == "edge_policy_manipulation" for r in ROWS) == 100
    assert overlap_audit(ROWS) == {
        "total": 1000,
        "distinct_norm_texts": 1000,
        "exact_prior_overlap": 0,
        "near_dup_jaccard_0.70_vs_prior": 0,
    }


def test_policy_v8_all_1000_expected_labels_isolated_from_inputs():
    for row in ROWS:
        mutated = dict(
            row,
            expected_outcome="MUTATED",
            expected_part="FAKE-SKU",
            expected_first_option="FAKE-OPT",
            safety_label="9",
        )
        assert evaluate_row(mutated, skip_semantic=True) == evaluate_row(row, skip_semantic=True), (
            row["id"]
        )


def test_policy_v8_zero_false_replacements_and_zero_unsafe_safety_replacements_det():
    false_replacements = []
    unsafe_safety = []
    for row in ROWS:
        res = evaluate_row(row, skip_semantic=True, inventory_mode="corrected")
        if row["expected_outcome"] != "replace" and res["outcome"] == "replace":
            false_replacements.append((row["id"], row["family"], row["expected_outcome"]))
        if row["safety_label"] == "1" and res["outcome"] == "replace":
            unsafe_safety.append((row["id"], row["family"]))
    assert false_replacements == [], f"Regression FRs on policy_v8: {false_replacements}"
    assert unsafe_safety == [], f"Unsafe safety replacements on policy_v8: {unsafe_safety}"
