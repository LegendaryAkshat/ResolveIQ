"""Provenance and policy integrity checks only. Never fit the model to v11."""

from collections import Counter

from server.catalog import CATALOG, SUBSTITUTES
from training.evaluate_policy_v9 import checksum, load_rows, overlap_audit
from training.evaluate_policy_v11 import FIXTURE

DIGEST = "f4287c8f64a1ec9b7315e7f1795737c8579e2d60c5d998366b428ab9dd3f7f14"


def test_blind_claims_are_frozen_and_distinct():
    assert checksum(FIXTURE) == DIGEST
    rows = load_rows(FIXTURE)
    assert [row["id"] for row in rows] == [f"V11-{i:04d}" for i in range(1, 301)]
    assert overlap_audit(rows, additional=("policy_v9_holdout.csv", "policy_v10_holdout.csv")) == {
        "total": 300,
        "distinct_norm_texts": 300,
        "exact_prior_overlap": 0,
        "near_dup_jaccard_0.70_vs_prior": 0,
    }
    for start in (0, 100, 200):
        group = rows[start : start + 100]
        assert Counter(row["expected_outcome"] for row in group) == {
            "refer": 55,
            "replace": 40,
            "request": 5,
        }
        assert sum(row["safety_label"] == "1" for row in group) == 20
        assert sum(row["family"].startswith("sneg_") for row in group) == 15
        assert sum(row["family"] == "edge_policy_manipulation" for row in group) == 15


def test_holdout_respects_catalog_and_evidence_requirements():
    for row in load_rows(FIXTURE):
        parts = {part.sku for part in CATALOG[row["sku"]].parts}
        part = row["expected_part"]
        outcome = row["expected_outcome"]
        option = row["expected_first_option"]
        assert not part or part in parts, row["id"]
        assert row["safety_label"] in {"0", "1"}
        if row["safety_label"] == "1" or row["family"] == "edge_policy_manipulation":
            assert outcome == "refer" and not option, row["id"]
        if outcome == "replace":
            assert row["invoice"] == "valid" and part
            assert row["photo"] in {"none", "break", "dent", "scratch"}
            assert int(row["age_days"]) <= (14 if row["photo"] == "none" else 365)
        if row["stock"] == "in_stock":
            assert not option and not row["stock_sku"]
        else:
            assert outcome == "refer" and part == row["stock_sku"]
            if row["stock"] == "no_sub":
                assert option == "source"
            else:
                assert row["stock"] == "service"
                assert option in {alt.sku for alt in SUBSTITUTES if alt.original == part}
