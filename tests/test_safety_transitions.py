"""Exercise persisted approvals and deliveries, including cases from the previous ruleset."""

from datetime import UTC, datetime

import pytest

from server import communication, resolutions, retrieval, sourcing, store
from server.models import Acknowledge, Action, Claim, ContactMessage, PlanAction, StockReceipt
from server.semantic_classifier import predict_safety

START = datetime(2026, 12, 26, 11, 0, tzinfo=UTC)


@pytest.fixture
def db(tmp_path):
    path = tmp_path / "held.db"
    store.initialize(path, False)
    with store.connection(path) as conn:
        yield conn


def open_case(db, number, *, source=False):
    order = f"ORD-10{number}"
    sku, part = ("NOL-03", "seat cushion") if source else ("AAR-01", "bolt")
    invoice = f"Order ID: {order}\nSKU: {sku}\nDate: 2026-12-22".encode()
    case = store.create_case(
        db,
        Claim(order=order, product=sku, customer="Test Buyer", complaint=f"One {part} is missing."),
        (invoice, "invoice.txt"),
        None,
        sample_time=START,
    )
    db.commit()
    if source:
        case = resolutions.decide(
            db,
            case["id"],
            PlanAction(action="source", version=1, note="Original requested"),
            at=START,
        )
        db.commit()
    return case


def test_saved_recommendation_rechecks_original_even_with_current_version(db):
    case = open_case(db, 1)
    original = store.get_case(db, case["id"])
    original["complaint"] = "No bolts are missing."
    store.save_case(db, case["id"], original)
    db.commit()
    before = store.inventory(db)
    with pytest.raises(store.Conflict):
        store.review(db, case["id"], Action(action="approve", version=1))
    assert store.inventory(db) == before
    assert not db.execute("SELECT 1 FROM reservations").fetchone()


def report(db, case):
    replied = communication.record(
        db,
        case["id"],
        ContactMessage(
            action="incoming",
            channel="Email",
            version=case["version"],
            text="The sofa collapsed and my child was injured.",
        ),
        at=START,
    )
    db.commit()
    assert replied["contact"]["safety"]
    reviewed = communication.record(
        db,
        case["id"],
        Acknowledge(action="reviewed", version=replied["version"], note="Review needed"),
        manager=True,
        at=START,
    )
    db.commit()
    return reviewed


@pytest.mark.parametrize("legacy", [False, True])
def test_safety_case_cannot_block_shared_delivery(db, legacy):
    first = open_case(db, 1, source=True)
    second = open_case(db, 2, source=True)
    held = report(db, first)
    if legacy:
        # Existing installations can have active supplier tickets with a prior safety reply.
        saved = store.get_case(db, held["id"])
        saved.update(status="Sourcing", supply=first["supply"], finding=first["finding"])
        store.save_case(db, held["id"], saved)
        db.commit()
    receipt = StockReceipt(
        action="receive",
        quantity=1,
        version=second["version"],
        reference="DEL-202",
        note="One cushion received",
    )
    ready = sourcing.update(db, second["id"], receipt, at=START)
    db.commit()
    assert ready["status"] == "In review"
    assert store.inventory(db)["NOL-SC-01"] == 1
    assert db.execute("SELECT COUNT(*) FROM stock_receipts").fetchone()[0] == 1
    assert store.get_case(db, held["id"])["status"] != "In review"


def test_restock_does_not_restore_an_offer_after_injury(db):
    case = report(db, open_case(db, 1, source=True))
    db.execute("UPDATE inventory SET units=1 WHERE sku='NOL-SC-01'")
    db.commit()
    with pytest.raises(store.Conflict):
        resolutions.decide(db, case["id"], PlanAction(action="refresh", version=case["version"]))
    assert case["finding"]["outcome"] == "refer"
    assert not case["finding"]["options"]
    assert "replacement" not in case["reply"].lower()


def test_tokenizer_exception_returns_unavailable(monkeypatch, caplog):
    def corrupt():
        raise ValueError("unreadable tokenizer")

    monkeypatch.setattr(retrieval, "ready", lambda: True)
    monkeypatch.setattr(retrieval, "raw_tokenizer", corrupt)
    result = predict_safety("The lamp fell on my shoes.")
    assert not result.available and result.error.startswith("inference_error")
    assert "inference unavailable" in caplog.text
