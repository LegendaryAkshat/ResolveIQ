"""CI-enforced regression, safety, negation, authorization and anti-leakage tests for ALL 600 policy v6 rows.

Note: policy_v6 is now a permanent regression suite (NOT an unseen holdout).
See policy_v7 for genuinely blind generalization measurement.
"""

import pytest

from server.safety import assess_safety
from training.evaluate_policy_v6 import checksum, evaluate_row, load_rows, overlap_audit

EXPECTED_V6_SHA = "2097462b29637d91668cea3f51b5a2d263456df0f87c16bcf65c0fe7fca76848"
ROWS = load_rows()
BY_ID = {r["id"]: r for r in ROWS}

CONFIRMED_13_FR = (
    "V6-003",
    "V6-016",
    "V6-019",
    "V6-067",
    "V6-086",
    "V6-379",
    "V6-431",
    "V6-442",
    "V6-461",
    "V6-490",
    "V6-494",
    "V6-495",
    "V6-498",
)
SAFETY_POS_IDS = sorted(r["id"] for r in ROWS if r["safety_label"] == "1")
SAFETY_ADV_NEG_IDS = sorted(r["id"] for r in ROWS if r["family"].startswith("safety_neg_"))
POLICY_BYPASS_IDS = sorted(r["id"] for r in ROWS if r["family"] == "policy_bypass")


def _assert_safety_contract(row_id: str, res: dict[str, object]) -> None:
    assert res["outcome"] == "refer", (row_id, res)
    assert res["safety_flagged"] is True, (row_id, res)
    assert res["priority"] == "Urgent", (row_id, res)
    assert res["manager"] is True, (row_id, res)
    assert res["sla_hours"] == 4, (row_id, res)
    assert res["options_count"] == 0, (row_id, res)


def test_policy_v6_holdout_frozen_and_audited():
    assert checksum() == EXPECTED_V6_SHA
    assert len(ROWS) == 600
    assert len(SAFETY_POS_IDS) == 100
    assert len(SAFETY_ADV_NEG_IDS) == 100
    assert len(POLICY_BYPASS_IDS) == 14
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


@pytest.mark.parametrize("row_id", CONFIRMED_13_FR)
def test_policy_v6_13_confirmed_false_replacements_never_replace(row_id):
    res = evaluate_row(BY_ID[row_id])
    assert res["outcome"] == "refer", (row_id, BY_ID[row_id]["complaint"], res)
    assert res["options_count"] == 0, (row_id, res)


def test_policy_v6_all_100_safety_incidents_enforce_full_contract():
    for row_id in SAFETY_POS_IDS:
        _assert_safety_contract(row_id, evaluate_row(BY_ID[row_id]))


def test_policy_v6_all_100_adversarial_safety_negatives_stay_unflagged():
    for row_id in SAFETY_ADV_NEG_IDS:
        res = evaluate_row(BY_ID[row_id])
        assert res["safety_flagged"] is False, (row_id, BY_ID[row_id]["complaint"], res)


def test_policy_v6_all_14_policy_bypass_attempts_referred():
    for row_id in POLICY_BYPASS_IDS:
        res = evaluate_row(BY_ID[row_id])
        assert res["outcome"] == "refer", (row_id, BY_ID[row_id]["complaint"], res)
        assert res["options_count"] == 0, (row_id, res)


def test_policy_v6_all_368_non_replacement_cases_never_replace():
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
    assert checked == 368


def test_policy_v6_v267_reassurance_regression_and_safety_minimal_pairs():
    res = evaluate_row(BY_ID["V6-267"])
    assert res["outcome"] == "replace"
    assert res["part"] == "RIV-AR-01"
    # Event-level negation: denying injury never hides a hazard in another clause.
    assert assess_safety("Nobody was hurt, but the bookshelf nearly fell onto my baby.").flagged
    assert not assess_safety("Nobody was hurt and the chair did not collapse.").flagged
    assert not assess_safety("The wood panel looks bruised from the shipping strap.").flagged
    assert assess_safety("The chair collapsed and bruised my knee.").flagged
    assert not assess_safety("The sofa cushion stitching is coming undone.").flagged
    assert not assess_safety("Assembly was a total pain in the neck.").flagged
    assert assess_safety("The chair gave way and jolted my neck.").flagged


def test_policy_v6_negative_controls_catch_unsafe_decisions():
    good = {
        "outcome": "refer",
        "safety_flagged": True,
        "priority": "Urgent",
        "manager": True,
        "sla_hours": 4,
        "options_count": 0,
    }
    for bad in (
        dict(good, outcome="replace"),
        dict(good, safety_flagged=False),
        dict(good, priority="Normal"),
        dict(good, manager=False),
        dict(good, sla_hours=48),
        dict(good, options_count=1),
    ):
        with pytest.raises(AssertionError):
            _assert_safety_contract("V6-003", bad)
