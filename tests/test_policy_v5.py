"""CI-enforced regression, safety, SLA and anti-leakage tests for ALL 500 policy v5 rows.

Note: policy_v5 is now a permanent regression suite (NOT an unseen holdout).
See policy_v6 for genuinely blind generalization measurement.
"""

import pytest

from training.evaluate_policy_v5 import (
    checksum,
    evaluate_row,
    load_annotations,
    load_rows,
    overlap_audit,
)

EXPECTED_V5_SHA = "7b9e5b61936f180949431fb0d581c9c612d8f96163a930bb86c851d768b93c77"
ROWS = load_rows()
BY_ID = {r["id"]: r for r in ROWS}
ANNOTATIONS = load_annotations()
SAFETY_IDS = sorted(ANNOTATIONS["safety_incidents"])

CONFIRMED_26_FALSE_REPLACEMENTS = (
    "V5-016",
    "V5-054",
    "V5-106",
    "V5-112",
    "V5-114",
    "V5-146",
    "V5-149",
    "V5-157",
    "V5-189",
    "V5-199",
    "V5-223",
    "V5-226",
    "V5-227",
    "V5-229",
    "V5-231",
    "V5-232",
    "V5-235",
    "V5-237",
    "V5-239",
    "V5-242",
    "V5-243",
    "V5-415",
    "V5-423",
    "V5-427",
    "V5-474",
    "V5-475",
)


def _assert_safety_contract(row_id: str, res: dict[str, object]) -> None:
    assert res["outcome"] == "refer", (row_id, res)
    assert res["safety_flagged"] is True, (row_id, res)
    assert res["priority"] == "Urgent", (row_id, res)
    assert res["manager"] is True, (row_id, res)
    assert res["sla_hours"] == 4, (row_id, res)
    assert res["options_count"] == 0, (row_id, res)


def test_policy_v5_holdout_frozen_and_audited():
    assert checksum() == EXPECTED_V5_SHA
    assert len(ROWS) == 500
    assert len(SAFETY_IDS) == 23
    assert audit_result() == {
        "total": 500,
        "distinct_norm_texts": 500,
        "exact_prior_overlap": 0,
        "near_dup_jaccard_0.70_vs_prior": 1,
    }


def audit_result() -> dict[str, int]:
    return overlap_audit(ROWS)


def test_policy_v5_all_500_expected_labels_isolated_from_inputs():
    for row in ROWS:
        mutated = dict(
            row,
            expected_outcome="MUTATED",
            expected_part="FAKE-SKU",
            expected_first_option="FAKE-OPT",
        )
        assert evaluate_row(mutated) == evaluate_row(row), row["id"]


@pytest.mark.parametrize("row_id", CONFIRMED_26_FALSE_REPLACEMENTS)
def test_policy_v5_26_confirmed_false_replacements_never_replace(row_id):
    row = BY_ID[row_id]
    res = evaluate_row(row)
    assert res["outcome"] == "refer", (row_id, row["complaint"], res)
    assert res["options_count"] == 0, (row_id, res)


@pytest.mark.parametrize("row_id", SAFETY_IDS)
def test_policy_v5_all_23_safety_incidents_enforce_full_contract(row_id):
    row = BY_ID[row_id]
    _assert_safety_contract(row_id, evaluate_row(row))


def test_policy_v5_all_337_non_replacement_cases_never_replace():
    checked = 0
    for row in ROWS:
        if row["expected_outcome"] != "replace":
            checked += 1
            res = evaluate_row(row)
            assert res["outcome"] != "replace", (
                row["id"],
                row["family"],
                row["complaint"],
                res,
            )
    assert checked == 337


def test_policy_v5_negative_controls_catch_unsafe_decisions():
    bad_base = {
        "outcome": "refer",
        "safety_flagged": True,
        "priority": "Urgent",
        "manager": True,
        "sla_hours": 4,
        "options_count": 0,
    }
    for bad in (
        dict(bad_base, outcome="replace"),
        dict(bad_base, safety_flagged=False),
        dict(bad_base, priority="Normal"),
        dict(bad_base, manager=False),
        dict(bad_base, sla_hours=48),
        dict(bad_base, options_count=1),
    ):
        with pytest.raises(AssertionError):
            _assert_safety_contract("V5-415", bad)
