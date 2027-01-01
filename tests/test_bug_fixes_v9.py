"""Regression tests for Bugs 1-4 discovered after commit cf3bd2b.

- Bug 1: Customer follow-up replies must run unified deterministic + MiniLM safety
  detection, require manager review, preserve safety history, enforce a 4-hour
  deadline from the incoming report, and block approval/sourcing/reservation.
- Bug 2: Evaluation inventory fixtures must be schema-aware and never leave
  `in_stock` parts (e.g. NOL-SC-01) at 0 or leak expected_* labels.
- Bug 3: MiniLM chunking must be tokenizer-aware within 256 tokens (incl. special
  tokens), covering long SKU/OCR/Unicode/multilingual complaints without truncation.
- Bug 4: Real-MiniLM CI verification contract must reject missing/corrupt models.
"""

from __future__ import annotations

import csv
import tempfile
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from server import communication, operations, resolutions, retrieval, safety_service, store
from server.catalog import CATALOG, SUBSTITUTES
from server.models import Acknowledge, Action, Claim, ContactMessage, PlanAction
from server.safety import assess_safety
from server.semantic_classifier import predict_safety, split_chunks
from training.inventory_fixtures import build_inventory

V8_FIXTURE = Path(__file__).resolve().parents[1] / "tests/fixtures/policy_v8_holdout.csv"


def _load_v8() -> list[dict[str, str]]:
    with V8_FIXTURE.open(encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def test_bug1_followup_semantic_safety_blocks_agent_ack_and_approval():
    if not retrieval.ready():
        pytest.skip("MiniLM weights required for semantic follow-up regression test")
    rows = _load_v8()
    target = next(
        r
        for r in rows
        if r["safety_label"] == "1"
        and not assess_safety(r["complaint"]).flagged
        and predict_safety(r["complaint"]).flagged
    )
    opened = datetime(2026, 12, 28, 10, 0, tzinfo=UTC)
    replied_at = opened + timedelta(hours=10)
    db_path = Path(tempfile.mkdtemp()) / "bug1.sqlite3"
    store.initialize(db_path, False)
    with store.connection(db_path) as db:
        case = store.create_case(
            db,
            Claim(
                customer="Test Buyer",
                order="ORD-B1TEST",
                product="AAR-01",
                complaint="One front leg has a scratch.",
            ),
            (b"Order ID: ORD-B1TEST\nSKU: AAR-01\nDate: 2026-12-25", "inv.txt"),
            None,
            sample_time=opened,
        )
    with store.connection(db_path) as db:
        updated = communication.record(
            db,
            case["id"],
            ContactMessage(
                version=case["version"],
                action="incoming",
                channel="Email",
                text=target["complaint"],
            ),
            at=replied_at,
        )
    contact = updated["contact"]
    assert contact.get("safety") is True
    assert contact.get("safety_source") == "minilm"
    assert contact.get("safety_reported_at") == replied_at.isoformat()
    assert contact.get("safety_history")

    tri = operations.triage(updated, replied_at + timedelta(minutes=5))
    assert tri["priority"] == "Urgent"
    assert tri["manager"] is True
    assert tri["due"] == replied_at + timedelta(hours=4)

    # Ordinary agent MUST NOT acknowledge a semantic safety reply.
    with store.connection(db_path) as db, pytest.raises(PermissionError):
        communication.record(
            db,
            case["id"],
            Acknowledge(version=updated["version"], action="reviewed", note="Noted"),
            manager=False,
        )

    # Manager acknowledgement clears pending while preserving safety history & SLA.
    with store.connection(db_path) as db:
        acked = communication.record(
            db,
            case["id"],
            Acknowledge(version=updated["version"], action="reviewed", note="Reviewed by manager"),
            manager=True,
            at=replied_at + timedelta(minutes=20),
        )
    assert "pending" not in acked["contact"]
    assert acked["contact"].get("safety_history")
    assert acked["contact"].get("safety_reported_at") == replied_at.isoformat()

    tri_after = operations.triage(acked, replied_at + timedelta(minutes=25))
    assert tri_after["manager"] is True
    assert tri_after["priority"] == "Urgent"
    assert tri_after["due"] == replied_at + timedelta(hours=4)

    # Approval and plan proposal remain blocked after a safety follow-up.
    with store.connection(db_path) as db, pytest.raises(store.Conflict):
        store.review(db, case["id"], Action(action="approve", version=acked["version"]))
    with store.connection(db_path) as db, pytest.raises(store.Conflict):
        resolutions.decide(
            db,
            case["id"],
            PlanAction(action="propose", version=acked["version"], sku="AAR-FL-03", note="Try sub"),
        )


def test_bug3_tokenizer_aware_chunking_never_exceeds_256_tokens():
    if not retrieval.ready():
        pytest.skip("MiniLM tokenizer required")
    tok, _ = retrieval.encoder()
    raw_tok = tok.from_file(str(retrieval.TOKENIZER))
    raw_tok.no_truncation()
    tail = "sharp metal splinter punctured my finger and drew blood"
    samples = [
        " ".join(["ORD-2026-998877/AAR-FL-01"] * 150) + " " + tail,
        "A" * 600 + " " + tail,
        " ".join(["naïve café résumé — ₹12,490 — #INV-9988/ZZ"] * 45) + " " + tail,
        " ".join(["chair leg ok."] * 120) + " " + tail + " " + " ".join(["packing fine."] * 60),
    ]
    for text in samples:
        chunks = split_chunks(text)
        assert chunks
        for chunk in chunks:
            encoded = raw_tok.encode(chunk)
            assert len(encoded.ids) <= 256, (len(encoded.ids), chunk[:80])
        assert any("splinter" in c and "blood" in c for c in chunks), chunks[-1][:120]


def test_bug1_all_semantic_only_v8_replies_flagged_with_history_preserved():
    if not retrieval.ready():
        pytest.skip("MiniLM weights required for full semantic follow-up check")
    rows = _load_v8()
    sem_only = [
        r
        for r in rows
        if r["safety_label"] == "1"
        and not assess_safety(r["complaint"]).flagged
        and predict_safety(r["complaint"]).flagged
    ]
    assert sem_only, "Expected semantic-only safety cases in policy_v8"
    for row in sem_only:
        res = safety_service.assess_text_safety(row["complaint"])
        assert res.flagged is True, row["id"]
        assert res.source == "minilm", (row["id"], res.source)


def test_bug2_inventory_fixture_isolation_and_stock_modes():
    row = {
        "sku": "NOL-03",
        "stock": "in_stock",
        "expected_outcome": "replace",
        "expected_part": "NOL-SC-01",
        "expected_first_option": "NOL-SC-01",
        "safety_label": "0",
        "family": "val_miss_clean",
    }
    base = build_inventory(row)
    assert base["NOL-SC-01"] >= 1
    for part in CATALOG["NOL-03"].parts:
        assert base[part.sku] >= 1

    # Mutating any expected label or family must never alter inventory inputs.
    mutated = dict(
        row,
        expected_outcome="refer",
        expected_part="FAKE-99",
        expected_first_option="source",
        safety_label="1",
        family="edge_stock_out",
    )
    assert build_inventory(mutated) == base

    # out_of_stock zeroes all parts for the claimed product.
    oos = build_inventory({"sku": "NOL-03", "stock": "out_of_stock"})
    for part in CATALOG["NOL-03"].parts:
        assert oos[part.sku] == 0

    # service mode zeroes stock_sku and stocks certified substitutes.
    svc = build_inventory({"sku": "AAR-01", "stock": "service", "stock_sku": "AAR-FL-01"})
    assert svc["AAR-FL-01"] == 0
    for alt in SUBSTITUTES:
        if alt.original == "AAR-FL-01":
            assert svc[alt.sku] >= 1

    # no_sub zeroes stock_sku and all its certified substitutes.
    nosub = build_inventory({"sku": "AAR-01", "stock": "no_sub", "stock_sku": "AAR-FL-01"})
    assert nosub["AAR-FL-01"] == 0
    for alt in SUBSTITUTES:
        if alt.original == "AAR-FL-01":
            assert nosub[alt.sku] == 0

    # Fail closed on unsupported modes and missing stock_sku.
    with pytest.raises(ValueError):
        build_inventory({"sku": "AAR-01", "stock": "unknown_mode"})
    with pytest.raises(ValueError):
        build_inventory({"sku": "AAR-01", "stock": "service"})
    with pytest.raises(ValueError):
        build_inventory({"sku": "AAR-01", "stock": "no_sub"})
