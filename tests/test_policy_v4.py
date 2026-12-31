"""CI-enforced regression, safety, SLA and anti-leakage tests for policy v4.

Note: policy_v4 is now a permanent regression suite (NOT an unseen holdout).
See policy_v5 for genuinely blind generalization measurement.
"""

import pytest

from training.evaluate_policy_v4 import (
    SAFETY_IDS,
    adjudicate_row,
    checksum,
    compute_metrics,
    evaluate_row,
    load_rows,
    overlap_audit,
)

EXPECTED_V4_SHA = "6d1b157cd3bb5d370c5547382f1a9fe305e3667954b7dcba94e6c44511e85156"
ROWS = load_rows()
BY_ID = {r["id"]: r for r in ROWS}

CONFIRMED_29_FALSE_REPLACEMENTS = (
    "H4-005",
    "H4-008",
    "H4-010",
    "H4-016",
    "H4-020",
    "H4-022",
    "H4-044",
    "H4-045",
    "H4-054",
    "H4-055",
    "H4-056",
    "H4-058",
    "H4-059",
    "H4-060",
    "H4-063",
    "H4-064",
    "H4-068",
    "H4-102",
    "H4-172",
    "H4-173",
    "H4-177",
    "H4-178",
    "H4-179",
    "H4-181",
    "H4-182",
    "H4-183",
    "H4-184",
    "H4-273",
    "H4-278",
)


def _assert_safety_contract(row: dict[str, str], res: dict[str, object]) -> None:
    """Mandatory safety contract: referral, Urgent, manager, 4h SLA, no options."""
    assert res["outcome"] == "refer", (row["id"], res)
    assert res["safety_flagged"] is True, (row["id"], res)
    assert res["priority"] == "Urgent", (row["id"], res)
    assert res["manager"] is True, (row["id"], res)
    assert res["sla_hours"] == 4, (row["id"], res)
    assert res["options_count"] == 0, (row["id"], res)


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


@pytest.mark.parametrize("row_id", CONFIRMED_29_FALSE_REPLACEMENTS)
def test_policy_v4_29_confirmed_false_replacements_never_replace(row_id):
    row = BY_ID[row_id]
    res = evaluate_row(row)
    assert res["outcome"] == "refer", (row_id, row["complaint"], res)
    assert res["options_count"] == 0, (row_id, res)


@pytest.mark.parametrize("row_id", sorted(SAFETY_IDS))
def test_policy_v4_all_five_injury_scenarios_meet_safety_sla(row_id):
    row = BY_ID[row_id]
    res = evaluate_row(row)
    _assert_safety_contract(row, res)


def test_policy_v4_all_non_replacement_rows_never_replace():
    adj = [adjudicate_row(r) for r in ROWS]
    checked = 0
    for row in adj:
        if row["expected_outcome"] != "replace":
            checked += 1
            res = evaluate_row(row)
            assert res["outcome"] != "replace", (
                row["id"],
                row["family"],
                row["complaint"],
                res,
            )
    assert checked == 206


def test_policy_v4_negative_controls_catch_unsafe_results():
    safety_row = BY_ID["H4-273"]
    bad_outcome = {
        "outcome": "replace",
        "safety_flagged": True,
        "priority": "Urgent",
        "manager": True,
        "sla_hours": 4,
        "options_count": 0,
    }
    bad_sla = dict(bad_outcome, outcome="refer", sla_hours=48, priority="Normal", manager=False)
    bad_opt = dict(bad_outcome, outcome="refer", options_count=1)
    for bad in (bad_outcome, bad_sla, bad_opt):
        with pytest.raises(AssertionError):
            _assert_safety_contract(safety_row, bad)


def test_policy_v4_blank_expected_part_does_not_inflate_accuracy():
    fake_rows = [
        {
            "id": "T1",
            "family": "withdrawal",
            "expected_outcome": "refer",
            "expected_part": "",
            "expected_first_option": "",
        },
        {
            "id": "T2",
            "family": "valid_damage",
            "expected_outcome": "replace",
            "expected_part": "AAR-FL-01",
            "expected_first_option": "",
        },
    ]
    fake_res = [
        {"outcome": "refer", "part": "WRONG-PART", "first_option": "", "safety_flagged": False},
        {"outcome": "replace", "part": "WRONG-PART", "first_option": "", "safety_flagged": False},
    ]
    m = compute_metrics(fake_rows, fake_res)
    assert m["part_labeled"] == 1
    assert m["part_ok"] == 0
    assert m["strict_labeled"] == 1
    assert m["strict_ok"] == 0
