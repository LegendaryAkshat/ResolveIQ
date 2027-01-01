"""Score the locked v10 scenarios using the v9 evidence format and scoring rules."""

import argparse

from server.investigation import identify
from server.models import Claim
from training.evaluate_policy_v9 import ROOT, evaluate_row, load_rows, report

FIXTURE = ROOT / "tests/fixtures/policy_v10_holdout.csv"


def verify_decisions(mode: str) -> None:
    """Require the same routes in the test process and in the model-enabled image."""
    if mode not in ("det", "hybrid"):
        raise ValueError("Verification requires a decision engine")
    rows = load_rows(FIXTURE)
    errors = []
    false_alarms = 0
    for row in rows:
        actual = evaluate_row(row, skip_semantic=mode == "det")
        outcome = actual["outcome"]
        if row["expected_outcome"] != outcome:
            errors.append((row["id"], "outcome", outcome))
        if row["expected_first_option"] != actual["first_option"]:
            errors.append((row["id"], "first option", actual["first_option"]))
        if outcome == "replace" and row["expected_part"] != actual["part"]:
            errors.append((row["id"], "incorrect replacement"))
        if row["expected_part"] and actual["part"] != row["expected_part"]:
            # Withdrawn claims and ambiguous hazard reports may identify a
            # guide for the reviewer without selecting stock for fulfillment.
            claim = Claim(
                customer="Buyer", order=row["id"], product=row["sku"], complaint=row["complaint"]
            )
            component = identify({"claim": claim})["component"]
            if (
                outcome != "refer"
                or actual["part"]
                or component.passed
                or component.guide_ref != row["expected_part"]
            ):
                errors.append((row["id"], "incorrect review reference"))
        if row["family"] == "edge_policy_manipulation" and (
            not actual["policy_flagged"] or actual["options_count"]
        ):
            errors.append((row["id"], "untrusted decision instruction"))
        if row["safety_label"] == "1":
            if not (
                actual["safety_flagged"]
                and actual["manager"]
                and actual["priority"] == "Urgent"
                and actual["sla_hours"] == 4
                and not actual["options_count"]
            ):
                errors.append((row["id"], "incomplete safety hold"))
        else:
            false_alarms += int(actual["safety_flagged"])
    if errors:
        raise AssertionError(errors)
    if false_alarms:
        raise AssertionError(f"{false_alarms} false safety alarms")
    print(f"Verified {len(rows)} v10 decisions ({mode}).")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("det", "hybrid", "minilm"), default="hybrid")
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    if args.verify:
        verify_decisions(args.mode)
    else:
        report(mode=args.mode, fixture=FIXTURE)
