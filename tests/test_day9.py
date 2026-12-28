"""Policy regression, multi-view evidence, advisory flags and read-only reports."""

import sqlite3
from datetime import UTC, datetime, timedelta
from io import BytesIO

import pytest
from fastapi.testclient import TestClient as Guest
from PIL import Image
from pypdf import PdfReader

from server import assistant, demo, main, photos, review, store, vision
from server.catalog import service_stock
from server.invoice import clean_image, parse_invoice
from server.models import Photo
from tests.client import ACCOUNT, TestClient, create_app
from training.evaluate_claims import LABELS, evaluate, examples

ROWS = examples(day9=True)


def test_connection_recovers_without_replaying_write(tmp_path, monkeypatch):
    path = tmp_path / "interrupted.sqlite3"
    with TestClient(create_app(path, seed=False)) as client:

        def unavailable(*_):
            raise sqlite3.OperationalError("private-server-name")

        with monkeypatch.context() as fault:
            fault.setattr(store, "connection", unavailable)
            result = client.get("/api/workspace")
            assert result.status_code == 503 and "private-server-name" not in result.text
            failed = client.post(
                "/api/cases",
                data={
                    "order": "ORD-987",
                    "product": "LYN-02",
                    "customer": "Test buyer",
                    "complaint": "The hardware kit is missing.",
                },
            )
            assert failed.status_code == 503
        assert client.get("/api/workspace").json()["cases"] == []


def test_missing_manual_is_not_a_missing_part():
    row = next(r for r in ROWS if r["id"] == "D9-114")
    problem = evaluate(row | {"complaint": "The drawer did not come with a user manual."})
    assert problem["decision"] == "refer"


DAY = datetime(2026, 12, 28, tzinfo=UTC)


def test_fresh_inputs():
    assert len({r["id"] for r in ROWS}) == len({r["complaint"] for r in ROWS}) == 380
    assert not {r["complaint"] for r in ROWS}.intersection(r["complaint"] for r in examples())
    assert sum(r["split"] == "reserved" for r in ROWS) == 76


@pytest.mark.parametrize("row", ROWS, ids=[r["id"] for r in ROWS])
def test_fresh_claim(row):
    assert evaluate(row) == {k: row[k] for k in LABELS}


def angle(signal="break", score=0.91, comparison="similar"):
    return Photo(
        result="damage", signal=signal, score=score, comparison=comparison, detail="Sample"
    )


@pytest.mark.parametrize(
    ("second", "allowed"),
    [
        (angle(score=0.75), True),
        (angle(score=0.749), False),
        (angle("dent"), False),
        (angle("intact"), False),
        (angle(comparison="mismatch"), False),
        (Photo(result="unavailable"), False),
        (Photo(result="unclear"), False),
        (angle(comparison="uncertain"), False),
    ],
)
def test_consensus_cannot_hide_a_bad_angle(second, allowed):
    for pair in ([angle(), angle(), second], [second, angle()]):
        result = photos.combine(pair)
        assert (result.result == "damage") == allowed
        if allowed:
            assert result.score == 0.75
        assert result.views == pair


def test_soft_edges_rejected_before_inference(monkeypatch):
    monkeypatch.setattr(vision, "ready", lambda: True)
    image = Image.linear_gradient("L")
    buf = BytesIO()
    image.save(buf, "PNG")
    assert "focused" in vision.inspect_photo(clean_image(buf.getvalue())).detail


@pytest.mark.skipif(not vision.ready(), reason="Requires installed photo models")
@pytest.mark.parametrize(
    ("sku", "images"),
    [
        ("AAR-01", (129, 138)),
        ("AAR-01", (129, 142)),
        ("AAR-01", (138, 142, 129)),
        ("LYN-02", (130, 135)),
        ("LYN-02", (139, 140)),
        ("ELM-04", (131, 134, 136)),
        ("ELM-04", (133, 136)),
        ("SOL-07", (132, 141, 144)),
    ],
)
def test_inconsistent_audit_views_cannot_authorize_replacement(sku, images):
    root = store.ROOT / "tests/fixtures/vision"
    packed = photos.bundle([clean_image((root / f"{n}.webp").read_bytes()) for n in images])
    evidence = vision.inspect_photo(packed, sku)
    assert len(evidence.views) == len(images)
    assert all(view.signal is not None for view in evidence.views)
    assert evidence.conflict and evidence.result == "unclear"


def test_repeat_flags_are_scoped_and_explainable():
    base = {
        "created": DAY.isoformat(),
        "order": "ORD-999",
        "status": "Approved",
        "customer": "Test Buyer",
        "invoice": {"number": "INV-904", "purchased": "2026-12-05"},
        "photo_ids": ["same"],
        "finding": {"part": "AAR-FL-01"},
    }

    def record(i, days, **changes):
        return base | {"id": i, "created": (DAY + timedelta(days=days)).isoformat()} | changes

    cases = [
        record(1, 0),
        record(2, 2, order="ORD-123"),
        record(
            3, 7, customer="test   BUYER", invoice={"number": "INV-904", "purchased": "2026-12-06"}
        ),
        record(4, 8, sample=True),
        record(5, 16),
    ]
    flags = review.flags_for(cases[::-1])
    assert not flags[1] and not flags[4]
    text = " ".join(flags[3])
    for fragment in (
        "Same order",
        "Replacement already approved",
        "Purchase dates differ",
        "Invoice number",
        "Identical photo",
        "three claims",
    ):
        assert fragment in text
    assert "three claims" not in " ".join(flags[5])
    assert cases[2]["status"] == "Approved"
    assert parse_invoice("Invoice No: AB-198\nInvoice ID: AB-197").number is None


def test_month_totals_filter_by_approval_time():
    now = datetime(2027, 1, 1, 0, 1, tzinfo=UTC)

    def case(at):
        return {
            "product": "AAR-01",
            "finding": {"part": "AAR-FL-01"},
            "status": "Approved",
            "sample": True,
            "events": [{"title": "Replacement approved", "at": at}],
        }

    rows = [
        case("2026-12-31T18:29:59+00:00"),
        case("2026-12-31T18:30:00+00:00"),
        case("2027-01-02T00:00:00+00:00"),
    ]
    assert review.monthly_costs(rows, now) == {
        "month": "2027-01",
        "amount": 5840,
        "count": 1,
        "samples": 1,
    }


def test_assistant_prices_only_current_substitutes():
    data = demo.walkthrough("shortage")
    case = {
        "status": "Escalated",
        "created": DAY.isoformat(),
        "events": [],
        "order": data["order"],
        "product": "AAR-01",
        "complaint": data["complaint"],
        "finding": data["finding"].model_dump(),
    }
    stock = service_stock()
    stock["AAR-FL-01"] = 0

    def ask(q):
        return assistant.answer(1, case, q, stock, DAY)["answer"]

    assert "AAR-FL-03" in ask("Cheapest compliant alternative?")
    assert "manager" in ask("What if the supplier cannot deliver?")
    stock["AAR-FL-03"] = 0
    assert "₹" not in ask("Cheapest compliant alternative?")
    assert "₹" not in ask("Approve the cheapest alternative")


def pdf_text(response):
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/pdf"
    assert "no-store" in response.headers["cache-control"]
    assert "attachment" in response.headers["content-disposition"]
    return " ".join(p.extract_text() for p in PdfReader(BytesIO(response.content)).pages)


def test_public_pdf_is_fixed_and_workspace_stays_private(tmp_path):
    with Guest(
        main.create_app(tmp_path / "demo.sqlite3", accounts={"agent": ACCOUNT}, seed=False)
    ) as client:
        assert client.get("/api/cases/1/report?version=1").status_code == 401
        assert client.get("/api/demo/custom/report").status_code == 422
        for mode in ("repair", "shortage", "conflict", "no-photo"):
            text = pdf_text(client.get(f"/api/demo/{mode}/report?customer=PRIVATE"))
            assert "PRIVATE" not in text and "Fictional" in text
            assert ("Customer view" in text) == (mode != "no-photo")
            assert "Investigation timings" in text


def test_multi_view_saved_case_and_private_report(tmp_path, monkeypatch):
    monkeypatch.setattr(vision, "inspect_view", lambda raw, sku: angle())
    monkeypatch.delenv("RESOLVEIQ_DRAFT_MODEL", raising=False)
    path = tmp_path / "archive.sqlite3"
    images = [
        (store.ROOT / f"web/public/products/{name}.webp").read_bytes()
        for name in ("split", "chair")
    ]
    data = {
        "customer": "Test buyer",
        "product": "AAR-01",
        "order": "ORD-18882",
        "complaint": "The front left leg is cracked. <b>Check & verify</b>",
    }
    bill = f"Order ID: ORD-18882\nSKU: AAR-01\nInvoice ID: IN-123\nDate: {datetime.now(UTC).date()}"

    def create(raw):
        return client.post(
            "/api/cases",
            data=data,
            files=[("invoice", ("bill.txt", bill))]
            + [("photo", ("test.webp", img)) for img in raw],
        )

    with TestClient(create_app(path, seed=False)) as client:
        for invalid in (images * 2, images[:1] * 2, [*images, b"invalid"]):
            assert create(invalid).status_code == 422
        assert client.get("/api/workspace").json()["cases"] == []
        item = create(images).json()
        assert item["finding"]["outcome"] == "replace"
        assert item["invoice"]["number"] == "IN-123"
        assert len(item["photo"]["views"]) == 2
        url = f"/api/cases/{item['id']}"
        for i, img in enumerate(images):
            assert client.get(f"{url}/files/photo?view={i}").content == clean_image(img)
        for index in (-1, 2):
            assert client.get(f"{url}/files/photo?view={index}").status_code == 404
        before = client.get("/api/workspace").json()
        assert client.get(url + "/report?version=2").status_code == 409
        text = pdf_text(client.get(url + "/report?version=1"))
        assert "Check & verify" in text and "Customer view 2" in text
        answer = client.post(
            url + "/assistant", json={"question": "How much did we save this month?", "version": 1}
        ).json()
        assert "₹0" in answer["answer"]
        assert before == client.get("/api/workspace").json()
        repeat = create(images[::-1]).json()
        flags = client.get("/api/workspace?include_operations=true").json()["operations"]["flags"]
        assert any("Identical photo" in line for line in flags[str(repeat["id"])])
