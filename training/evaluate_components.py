"""Exercise component decisions and photo routing without storing claims."""

import csv
import sys
from datetime import date
from pathlib import Path

from server import retrieval, vision
from server.catalog import CATALOG
from server.investigation import identify, investigate
from server.invoice import clean_image
from server.models import Claim, Invoice

FIXTURES = Path(__file__).resolve().parents[1] / "tests/fixtures"
TODAY = date(2026, 12, 24)


def claim_for(product, text):
    return Claim(customer="Test Reviewer", order="TEST-004", product=product, complaint=text)


def descriptions(filename):
    with (FIXTURES / filename).open(encoding="utf-8") as source:
        yield from csv.DictReader(source)


def evaluate():
    for split, filename in (
        ("text", "components.csv"),
        ("holdout", "component_holdout.csv"),
        ("review", "component_review.csv"),
    ):
        for row in descriptions(filename):
            claim = claim_for(row["product"], row["complaint"])
            check = identify({"claim": claim})["component"]
            actual = check.summary if check.passed else "review"
            hint = check.detail if check.detail.startswith("MiniLM") else ""
            yield split, claim.product, claim.complaint, row["expected"] or "review", actual, hint

    with (FIXTURES / "vision/labels.csv").open(encoding="utf-8") as source:
        for row in csv.DictReader(source):
            wrong = row["mismatch"] == "1"
            if not wrong and row["image"] not in {"snapped", "drawer", "shelf"}:
                continue
            sku = row["sku"]
            folder = (
                vision.PUBLIC / "inspection"
                if row["split"] == "development"
                else FIXTURES / "vision"
            )
            image = folder / (row["image"] + ".webp")
            photo = vision.inspect_photo(clean_image(image.read_bytes()), sku)
            if photo.result == "unavailable":
                raise RuntimeError(image)
            part = next(
                p for p in CATALOG[sku].parts if p.initial_stock and "kit" not in p.name.lower()
            )
            claim = claim_for(sku, f"The {part.name} is cracked on arrival.")
            proof = Invoice(order=claim.order, product=sku, purchased=TODAY)
            finding = investigate(claim, proof, photo, TODAY, {part.sku: 1}, local_only=True)
            yield (
                "photo",
                sku,
                image.name,
                "refer" if wrong else "replace",
                finding.outcome,
                f"{photo.comparison} / {photo.signal} / {photo.result}",
            )


if __name__ == "__main__":
    if not (vision.ready() and retrieval.ready()):
        raise SystemExit("Install the local vision and MiniLM models first.")
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(["kind", "product", "input", "expected", "actual", "evidence"])
    writer.writerows(evaluate())
