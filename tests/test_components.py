import pytest

from server import vision
from server.catalog import CATALOG
from server.investigation import identify, investigate
from server.models import Invoice, Photo
from training.evaluate_components import TODAY, claim_for, descriptions, evaluate


@pytest.mark.parametrize("row", list(descriptions("components.csv")))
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
        ("AAR-01", "One washer is missing from the packet.", "AAR-HW-02"),
    ],
)
def test_part_selection_and_routing(sku, text, expected):
    claim = claim_for(sku, text)
    proof = Invoice(order=claim.order, product=sku, purchased=TODAY)
    photo = Photo() if "missing" in text else Photo(result="damage", detail="Sample crack")
    stock = {part.sku: 1 for part in CATALOG[sku].parts}
    finding = investigate(claim, proof, photo, TODAY, stock, local_only=True)
    assert finding.part == expected
    assert finding.outcome == ("replace" if expected else "refer")


@pytest.mark.skipif(not vision.ready(), reason="Install the local vision model")
def test_wrong_photos_cannot_support_replacement():
    negatives = [row for row in evaluate() if row[0] == "photo" and row[3] == "refer"]
    assert len(negatives) == 16
    for _, _, image, _, outcome, evidence in negatives:
        assert outcome == "refer" and evidence.startswith("mismatch"), image
