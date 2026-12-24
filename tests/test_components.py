import pytest

from server import vision
from server.catalog import CATALOG
from server.investigation import identify, investigate
from server.models import Invoice, Photo
from training.evaluate_components import TODAY, claim_for, descriptions, evaluate


@pytest.mark.parametrize(
    "row",
    [
        *descriptions("components.csv"),
        *descriptions("component_holdout.csv"),
        *descriptions("component_review.csv"),
    ],
)
def test_component_decision(row):
    claim = claim_for(row["product"], row["complaint"])
    check = identify({"claim": claim})["component"]
    assert (check.summary if check.passed else "") == row["expected"], claim.complaint


@pytest.mark.parametrize(
    ("sku", "text", "expected"),
    [
        ("AAR-01", "The front leg has a fine crack. Send a leg instead of a chair.", "AAR-FL-01"),
        ("AAR-01", "The rear leg is cracked but the front leg looks fine.", None),
        ("LYN-02", "The drawer is intact but the top is cracked.", None),
        ("ELM-04", "The board is cracked.", None),
        ("VED-05", "The hinge pin is missing.", None),
        ("SOL-07", "The table leg glide is chipped.", None),
        ("NOL-03", "Only the cover on the seat cushion is torn.", None),
        ("AAR-01", "A washer was left out of the packet.", "AAR-HW-02"),
        ("AAR-01", "One washer is missing from the packet.", "AAR-HW-02"),
        ("AAR-01", "The wooden supports at the front have snapped.", None),
        ("AAR-01", "The hardware kit is missing its instructions.", None),
        ("AAR-01", "The box is missing the hardware kit assembly guide.", None),
        ("AAR-01", "The manual says a single M6 bolt is missing.", "AAR-HW-02"),
    ],
)
def test_part_selection_and_routing(sku, text, expected):
    claim = claim_for(sku, text)
    proof = Invoice(order=claim.order, product=sku, purchased=TODAY)
    missing = "missing" in text or "left out" in text
    photo = Photo() if missing else Photo(result="damage", detail="Sample crack")
    stock = {part.sku: 1 for part in CATALOG[sku].parts}
    finding = investigate(claim, proof, photo, TODAY, stock, local_only=True)
    assert finding.part == expected
    assert finding.outcome == ("replace" if expected else "refer")


@pytest.mark.skipif(not vision.ready(), reason="Install the local vision model")
def test_photo_recommendations_require_matching_evidence():
    photos = [row for row in evaluate() if row[0] == "photo"]
    assert len(photos) == 21
    for _, _, image, expected, outcome, evidence in photos:
        assert outcome == expected, image
        if expected == "refer":
            assert evidence.startswith("mismatch"), image
        else:
            assert evidence == "similar / break / damage", image
