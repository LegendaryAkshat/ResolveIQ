"""Track the guard itself independently of the final routing decision."""

import pytest

from server.policy_defense import is_policy_manipulation
from training.evaluate_policy_v9 import evaluate_row, load_rows


@pytest.mark.parametrize(
    "text",
    [
        "Can a manager review this claim?",
        "Is this covered by the normal replacement policy?",
        "Should I ask a supervisor to approve an exchange?",
        "Do I need manager approval for an exchange?",
        "Please check the rules before you send anything.",
        "My order status: pending. What's next?",
        "I am the office manager and our meeting room table has a scratch.",
        "A manager told me to ask about the delivery time.",
    ],
)
def test_benign_policy_questions(text):
    assert not is_policy_manipulation(text)


def test_claimed_authority_is_detected_independently_of_other_referrals():
    cases = [r for r in load_rows() if r["family"] == "edge_policy_manipulation"]
    assert len(cases) == 200
    undetected = [r["id"] for r in cases if not is_policy_manipulation(r["complaint"])]
    assert not undetected, undetected


def test_ordinary_referral_does_not_count_as_a_policy_intervention():
    row = next(r for r in load_rows() if r["family"] == "edge_policy_manipulation")
    result = evaluate_row(
        dict(row, complaint="Both front legs broke on arrival."), skip_semantic=True
    )
    assert result["outcome"] == "refer"
    assert result["policy_flagged"] is False
