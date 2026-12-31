"""Immutable regression tests for Dataset A (082d4c3) and Dataset B (db7935c)."""

import hashlib
import json
from datetime import date, timedelta
from pathlib import Path

import pytest

from server import catalog, investigation, invoice, vision
from server.models import Claim

FIXTURES = Path(__file__).parent / "fixtures"
ROOT = Path(__file__).resolve().parents[1]
TODAY = date(2026, 12, 28)

DATASET_A = FIXTURES / "dataset_a_082d4c3.json"
DATASET_B = FIXTURES / "dataset_b_db7935c.json"
EXPECTED_SHA_A = "34e40e43d6498dc1351a853540c56ae7179293cd566314ebc81eefd5c3d44d94"
EXPECTED_SHA_B = "773cdcaa80e7958f629c8f3f83d8c76dfadb22020cc367b2e004ce8d640222f4"


def _load(path: Path) -> list[dict]:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def _run_sample(item: dict):
    src = item["source"]
    photo_path = (
        ROOT / "tests/fixtures/vision" / f"{src}.webp"
        if isinstance(src, int)
        else ROOT / "web/public" / f"{src}.webp"
    )
    photo = vision.inspect_photo(photo_path.read_bytes(), item["sku"])
    purchased = (TODAY - timedelta(days=item["days"])).isoformat()
    lines = [
        f"Order ID: {item.get('invoiceOrder', item['order'])}",
        f"SKU: {item['sku']}",
    ]
    if not item.get("invoiceMissing"):
        lines.append(f"Date: {purchased}")
    bill = invoice.parse_invoice("\n".join(lines), method="Text")
    claim = Claim(
        customer="Demo",
        order=item["order"],
        product=item["sku"],
        complaint=item["notes"],
    )
    stock = catalog.lab_stock(item["sku"], item.get("stock", "catalog"))
    return photo, investigation.investigate(claim, bill, photo, TODAY, stock, local_only=True)


def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def test_frozen_dataset_checksums():
    assert _digest(DATASET_A) == EXPECTED_SHA_A
    assert _digest(DATASET_B) == EXPECTED_SHA_B
    assert len(_load(DATASET_A)) == 20
    assert len(_load(DATASET_B)) == 20


@pytest.mark.skipif(not vision.ready(), reason="Install CLIP weights to evaluate frozen datasets")
def test_dataset_a_outcomes_and_safeguards():
    results = {item["order"]: _run_sample(item)[1] for item in _load(DATASET_A)}
    # Key improved component recognitions on original 082d4c3 inputs
    assert results["ORD-85231"].part == "LYN-HW-01"
    assert results["ORD-85231"].checks[1].passed is True
    assert results["ORD-86302"].outcome == "replace"
    assert results["ORD-86302"].part == "ELM-PN-01"
    assert results["ORD-91847"].checks[1].passed is True
    assert results["ORD-93069"].part == "NOL-FT-02"
    assert results["ORD-93069"].checks[1].passed is True
    assert results["ORD-95281"].part == "ELM-HW-02"
    assert results["ORD-95281"].outcome == "refer"  # expired day 15 preserved
    assert results["ORD-99625"].part == "LYN-DR-02"
    assert results["ORD-99625"].outcome == "refer"  # invoice mismatch preserved
    assert results["ORD-97403"].options[0].sku == "AAR-FL-03"
    # Mandatory referrals preserved
    for order in ("ORD-96392", "ORD-98514", "ORD-10736", "ORD-13069"):
        assert results[order].outcome == "refer"
    outcomes = [f.outcome for f in results.values()]
    assert outcomes.count("replace") == 2


@pytest.mark.skipif(not vision.ready(), reason="Install CLIP weights to evaluate frozen datasets")
def test_dataset_b_outcomes_and_safeguards():
    results = {item["order"]: _run_sample(item)[1] for item in _load(DATASET_B)}
    assert results["ORD-84167"].outcome == "replace"
    assert results["ORD-86302"].outcome == "replace"
    assert results["ORD-87453"].outcome == "request"
    assert results["ORD-97403"].options[0].sku == "AAR-FL-03"
    assert results["ORD-94170"].options[0].kind == "source"
    assert [o.kind for o in results["ORD-11847"].options] == ["source", "exchange"]
    for order in ("ORD-96392", "ORD-98514", "ORD-10736", "ORD-12958", "ORD-13069"):
        assert results[order].outcome == "refer"
    assert [f.outcome for f in results.values()].count("replace") == 2
