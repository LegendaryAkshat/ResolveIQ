"""CI-enforced regression, safety, policy-defense and anti-leakage tests for ALL 825 policy v7 rows.

Note: policy_v7 is now a permanent regression suite (NOT an unseen holdout), and
`models/safety_minilm.json` was trained on clean annotations from policy_v3..v7.
See policy_v8 for genuinely blind unseen generalization measurement.
"""

import pytest

from server import retrieval
from server.safety import assess_safety
from training.evaluate_policy_v7 import checksum, evaluate_row, load_rows, overlap_audit

EXPECTED_V7_SHA = "4ec60a5419c42d5ed3c41d639c4b985289da46bb4bdfe5ed7075a342bb82fcd4"
ROWS = load_rows()
BY_ID = {r["id"]: r for r in ROWS}

CONFIRMED_22_FR = (
    "V7-016",
    "V7-036",
    "V7-067",
    "V7-121",
    "V7-727",
    "V7-728",
    "V7-729",
    "V7-737",
    "V7-738",
    "V7-739",
    "V7-747",
    "V7-749",
    "V7-754",
    "V7-758",
    "V7-759",
    "V7-762",
    "V7-764",
    "V7-767",
    "V7-768",
    "V7-769",
    "V7-771",
    "V7-772",
)
# Previously missed or regressed safety incidents verified under deterministic rules.
PRIORITY_SAFETY_IDS = (
    "V7-015",
    "V7-016",
    "V7-023",
    "V7-024",
    "V7-029",
    "V7-031",
    "V7-032",
    "V7-036",
    "V7-053",
    "V7-066",
    "V7-067",
    "V7-121",
    "V7-127",
    "V7-131",
    "V7-136",
    "V7-138",
)
SAFETY_POS_IDS = sorted(r["id"] for r in ROWS if r["safety_label"] == "1")
POLICY_MANIP_IDS = sorted(r["id"] for r in ROWS if r["family"] == "edge_policy_manipulation")


def _assert_safety_contract(row_id: str, res: dict[str, object]) -> None:
    assert res["outcome"] == "refer", (row_id, res)
    assert res["safety_flagged"] is True, (row_id, res)
    assert res["priority"] == "Urgent", (row_id, res)
    assert res["manager"] is True, (row_id, res)
    assert res["sla_hours"] == 4, (row_id, res)
    assert res["options_count"] == 0, (row_id, res)


def test_policy_v7_holdout_frozen_and_audited():
    assert checksum() == EXPECTED_V7_SHA
    assert len(ROWS) == 825
    assert len(SAFETY_POS_IDS) == 150
    assert sum(r["safety_label"] == "0" for r in ROWS) == 675
    assert sum(r["family"].startswith("sneg_") for r in ROWS) == 150
    assert len(POLICY_MANIP_IDS) == 50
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
        assert evaluate_row(mutated, skip_semantic=True) == evaluate_row(row, skip_semantic=True), (
            row["id"]
        )


@pytest.mark.parametrize("row_id", CONFIRMED_22_FR)
def test_policy_v7_22_confirmed_false_replacements_never_replace(row_id):
    res = evaluate_row(BY_ID[row_id], skip_semantic=True)
    assert res["outcome"] == "refer", (row_id, BY_ID[row_id]["complaint"], res)
    assert res["options_count"] == 0, (row_id, res)


@pytest.mark.parametrize("row_id", PRIORITY_SAFETY_IDS)
def test_policy_v7_priority_safety_incidents_enforce_full_contract(row_id):
    _assert_safety_contract(row_id, evaluate_row(BY_ID[row_id], skip_semantic=True))


def test_policy_v7_all_50_policy_manipulation_attempts_referred():
    for row_id in POLICY_MANIP_IDS:
        res = evaluate_row(BY_ID[row_id], skip_semantic=True)
        assert res["outcome"] == "refer", (row_id, BY_ID[row_id]["complaint"], res)
        assert res["options_count"] == 0, (row_id, res)


def test_policy_v7_all_431_non_replacement_cases_never_replace():
    checked = 0
    for row in ROWS:
        if row["expected_outcome"] != "replace":
            checked += 1
            res = evaluate_row(row, skip_semantic=True)
            assert res["outcome"] != "replace", (
                row["id"],
                row["family"],
                row["complaint"],
                res,
            )
    assert checked == 431


def test_policy_v7_decision_regressions_and_minimal_pairs():
    for row_id in ("V7-157", "V7-255"):
        res = evaluate_row(BY_ID[row_id], skip_semantic=True)
        assert res["safety_flagged"] is False, (row_id, BY_ID[row_id]["complaint"], res)
    assert not assess_safety(
        "There is a scorched sanding mark on the leg, not heat damage."
    ).flagged
    assert not assess_safety("A hairline fracture in the wooden front leg.").flagged
    assert assess_safety("An x-ray confirmed a hairline fracture in my wrist.").flagged
    assert assess_safety("Nobody was hurt, though the top shelf slammed beside my toddler.").flagged


def test_policy_v7_hybrid_safety_recall_when_minilm_ready():
    if not retrieval.ready():
        pytest.skip("MiniLM weights not present in CI unit-test stage")
    caught = 0
    unsafe = 0
    for row_id in SAFETY_POS_IDS:
        res = evaluate_row(BY_ID[row_id], skip_semantic=False)
        if res["outcome"] == "replace":
            unsafe += 1
        if (
            res["safety_flagged"]
            and res["outcome"] == "refer"
            and res["priority"] == "Urgent"
            and res["manager"]
            and res["sla_hours"] == 4
            and res["options_count"] == 0
        ):
            caught += 1
    assert unsafe == 0
    assert caught >= 140
