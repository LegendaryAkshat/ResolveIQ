from datetime import date, timedelta

import pytest

from server.investigation import investigate
from server.models import Claim, Invoice, Photo

TODAY = date(2026, 12, 21)
CLAIM = Claim(
    customer="Maya Rai",
    product="AAR-01",
    order="OR-1842",
    complaint="The front left leg cracked when I opened the box.",
)
PROOF = Invoice(order=CLAIM.order, product=CLAIM.product, purchased=TODAY)
DAMAGE = Photo(result="damage", detail="Possible split.")


def run(text=CLAIM.complaint, proof=PROOF, photo=DAMAGE, stock=3):
    return investigate(
        CLAIM.model_copy(update={"complaint": text}),
        proof,
        photo,
        TODAY,
        {"AAR-FL-01": stock, "AAR-HW-02": stock},
    )


@pytest.fixture(autouse=True)
def local_only(monkeypatch):
    monkeypatch.delenv("RESOLVEIQ_DRAFT_MODEL", raising=False)


def test_replacement_explains_each_source():
    finding = run()
    assert finding.outcome == "replace"
    assert finding.part == "AAR-FL-01"
    assert "Maya" in finding.reply
    assert all(c.passed and c.evidence for c in finding.checks)
    assert any("§2.1" in c.source for c in finding.checks)


@pytest.mark.parametrize(
    ("complaint", "days", "expected"),
    [
        ("My front leg broke", 365, "replace"),
        ("My front leg broke", 366, "refer"),
        ("My front leg broke", -1, "refer"),
        ("Missing hardware kit", 14, "replace"),
        ("Missing hardware kit", 15, "refer"),
    ],
)
def test_reporting_window(complaint, days, expected):
    proof = PROOF.model_copy(update={"purchased": TODAY - timedelta(days=days)})
    photo = Photo() if complaint.startswith("Missing") else DAMAGE
    assert run(complaint, proof, photo).outcome == expected


@pytest.mark.parametrize(
    "complaint",
    [
        "My chair is broken",
        "Both front legs are cracked",
        "I dropped the chair and the front leg cracked",
        "My front leg isn't damaged but the back rest is",
        "My front leg is not broken",
        "My front leg cracked and the bolts are missing",
        "My front leg broke and I got hurt",
        "My rear leg is broken",
        "I want a replacement front leg",
    ],
)
def test_uncertain_claims_need_a_specialist(complaint):
    assert run(complaint).outcome == "refer"


def test_evidence_gates():
    assert run(photo=Photo()).outcome == "request"
    assert run(proof=Invoice()).outcome == "request"
    assert run(photo=Photo(result="unclear")).outcome == "refer"
    assert run(stock=0).outcome == "refer"
    assert run(proof=PROOF.model_copy(update={"order": "OR-9999"})).outcome == "refer"
    assert run(proof=PROOF.model_copy(update={"product": "LYN-02"})).outcome == "refer"
    assert run("Missing bolts", photo=Photo()).outcome == "replace"


def test_semantic_match_is_only_a_hint():
    from server import retrieval

    if not retrieval.ready():
        pytest.skip("Run python -m server.download for local MiniLM")
    claim = Claim(
        customer="Rohan Shah",
        product="LYN-02",
        order="OR-1843",
        complaint="The pull out storage box under my desk broke",
    )
    proof = Invoice(order=claim.order, product=claim.product, purchased=TODAY)
    result = investigate(claim, proof, DAMAGE, TODAY, {"LYN-DR-02": 2})
    assert result.part is None and result.outcome == "refer"
    assert any("LYN-DR-02" in check.detail for check in result.checks)
    assert retrieval.suggest_part("LYN-02", "Where is my delivery?") is None


def test_conflicting_evidence_overrides_eligible_claim():
    assert run("Missing hardware kit", photo=DAMAGE).outcome == "refer"
    photo = Photo(result="damage", signal="scratch", comparison="similar", score=0.95)
    assert run(photo=photo).outcome == "refer"
    assert run("The front leg is scratched", photo=photo).outcome == "replace"
    photo.comparison = "mismatch"
    assert run("The front leg is scratched", photo=photo).outcome == "refer"
    assert run("The front leg is dented", photo=Photo()).outcome == "request"
    assert run("The front leg is not scratched", photo=photo).outcome == "refer"
