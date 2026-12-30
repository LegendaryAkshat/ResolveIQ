from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from io import BytesIO
from pathlib import Path

import pytest
from pypdf import PdfWriter

from server import invoice_items, store, vision
from server.invoice import clean_image
from tests.client import TestClient, create_app

FORM = {"customer": "Ananya S", "product": "LYN-02", "complaint": "The assembly kit is missing."}


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.delenv("RESOLVEIQ_DRAFT_MODEL", raising=False)
    with TestClient(create_app(tmp_path / "test.db", seed=False)) as test:
        yield test


def create(client, order="ORD-042"):
    invoice = f"Order: {order}\nSKU: LYN-02\nDate: {datetime.now(UTC).date()}"
    response = client.post(
        "/api/cases", data={**FORM, "order": order}, files={"invoice": ("bill.txt", invoice)}
    )
    assert response.status_code == 201
    return response.json()


def act(client, case, action, note=""):
    return client.post(
        f"/api/cases/{case['id']}/actions",
        json={"action": action, "version": case["version"], "note": note},
    )


def remaining(client):
    return client.get("/api/workspace").json()["inventory"]["LYN-HW-01"]


LAB = {**FORM, "order": "ORD-042", "reported": "2026-12-22"}
PROOF = "Order ID: ORD-042\nSKU: LYN-02\nDate: 2026-12-08"


@pytest.mark.parametrize("product", ["LYN-02", " LYN-02 "])
def test_lab_uses_validated_sku_for_empty_stock(client, product):
    response = client.post(
        "/api/lab/run",
        data={**LAB, "product": product, "stock_mode": "empty"},
        files={"invoice": ("order.txt", PROOF)},
    )
    assert response.status_code == 200
    assert response.json()["finding"]["outcome"] == "refer"


def test_lab_runs_the_same_checks_without_writes_or_external_drafts(client, monkeypatch):
    import openai

    def unexpected_model_call(*args, **kwargs):
        pytest.fail("The sandbox must stay local even if draft generation is configured")

    monkeypatch.setenv("RESOLVEIQ_DRAFT_MODEL", "configured")
    monkeypatch.setenv("OPENAI_API_KEY", "test-only")
    monkeypatch.setattr(openai, "OpenAI", unexpected_model_call)
    files = {"invoice": ("order.txt", PROOF)}
    before = client.get("/api/workspace").json()
    result = client.post("/api/lab/run", data=LAB, files=files)
    assert result.headers["cache-control"] == "no-store"
    finding = result.json()["finding"]
    assert finding["outcome"] == "replace" and finding["part"] == "LYN-HW-01"
    assert finding["writer"] == "Local template"
    assert client.get("/api/workspace").json() == before

    # Even if real stock is reserved, repeating this experiment is deterministic.
    monkeypatch.delenv("RESOLVEIQ_DRAFT_MODEL")
    case = create(client)
    assert act(client, case, "approve").status_code == 200
    assert client.post("/api/lab/run", data=LAB, files=files).json() == result.json()
    assert remaining(client) == before["inventory"]["LYN-HW-01"] - 1


@pytest.mark.parametrize(
    ("text", "outcome", "reason"),
    [
        ("Order ID: ORD-042", "request", "purchase date"),
        (PROOF + "\nSKU: AAR-01", "refer", "more than one product SKU"),
        (PROOF + "\nOrder: ORD-133", "refer", "more than one order ID"),
        (PROOF + "\nDate: 2026-12-09", "refer", "more than one purchase date"),
        (PROOF.replace("LYN-02", "AAR-01"), "refer", "AAR-01 differs from claim LYN-02"),
        (PROOF.replace("12-08", "12-07"), "refer", "outside"),
        (PROOF.replace("12-08", "12-23"), "refer", "after the report date"),
    ],
)
def test_lab_explains_why_a_replacement_is_blocked(client, text, outcome, reason):
    response = client.post("/api/lab/run", data=LAB, files={"invoice": ("invoice.txt", text)})
    finding = response.json()["finding"]
    assert finding["outcome"] == outcome
    assert reason in " ".join(finding["reasons"])


def test_conflicting_fields_escalate_a_real_case(client):
    files = {"invoice": ("bill.txt", PROOF + "\nOrder ID: ORD-999")}
    case = client.post("/api/cases", data=LAB, files=files).json()
    assert case["invoice"]["conflicts"] == ["order"]
    assert case["status"] == "Escalated"
    assert act(client, case, "approve").status_code == 409


def test_lab_validates_uploads_and_handles_absent_evidence(client):
    assert client.post("/api/lab/run", data=LAB).json()["finding"]["outcome"] == "request"
    for field in ("invoice", "photo"):
        bad_upload = {field: ("invalid.png", b"invalid")}
        assert client.post("/api/lab/run", data=LAB, files=bad_upload).status_code == 422
    assert client.post("/api/lab/run", data={**LAB, "product": "unknown"}).status_code == 422
    assert client.get("/api/workspace").json()["cases"] == []


def test_approve_once_per_order(client):
    before = remaining(client)
    case = create(client)
    assert remaining(client) == before
    approved = act(client, case, "approve").json()
    assert approved["status"] == "Approved"
    assert "LYN-HW-01" in approved["events"][-1]["detail"]
    assert act(client, case, "approve").status_code == 409
    assert act(client, create(client), "approve").status_code == 409
    assert remaining(client) == before - 1


@pytest.mark.parametrize(
    "complaint,second_date,eligible",
    [
        ("A bolt is missing.", "", True),
        ("The bolts are not missing.", "", False),
        ("No bolts are missing.", "", False),
        ("There are no missing screws.", "", False),
        ("I thought the bolts were missing but I found them.", "", False),
        ("The bolts are here but the user manual is missing.", "", False),
        ("I received all the screws. Nothing is missing.", "", False),
        ("The box came without instructions. All bolts were included.", "", False),
        ("A bolt is missing.", "2020-01-01", False),
        ("A bolt is missing.", "1/1/2020", False),
        ("A bolt is missing.", "01 Jan 2020", False),
        ("A bolt is missing.", "unreadable", False),
    ],
)
def test_hardware_approval_requires_clear_claim_and_proof(client, complaint, second_date, eligible):
    def units():
        return client.get("/api/workspace").json()["inventory"]["AAR-HW-02"]

    initial = units()
    invoice = f"Order: ORD-4876\nSKU: AAR-01\nDate: {datetime.now(UTC).date()}"
    if second_date:
        invoice += f"\nDate: {second_date}"
    response = client.post(
        "/api/cases",
        data={**FORM, "order": "ORD-4876", "product": "AAR-01", "complaint": complaint},
        files={"invoice": ("proof.txt", invoice)},
    )
    assert response.status_code == 201
    case = response.json()
    assert case["finding"]["outcome"] == ("replace" if eligible else "refer")
    assert units() == initial
    assert act(client, case, "approve").status_code == (200 if eligible else 409)
    assert units() == initial - int(eligible)


@pytest.mark.parametrize("change", ["none", "complaint", "date", "injury"])
def test_approval_rechecks_older_recommendations(tmp_path, monkeypatch, change):
    monkeypatch.delenv("RESOLVEIQ_DRAFT_MODEL", raising=False)
    path = tmp_path / "previous.db"
    with TestClient(create_app(path, seed=False)) as client:
        case = create(client)
        with store.connection(path) as db:
            record = store.get_case(db, case["id"])
            del record["checks_version"]
            if change == "complaint":
                record["complaint"] = "No screws are missing."
            if change == "injury":
                record["checks_version"] = 5
                record["complaint"] = "The assembly kit is missing. The edge cut my left hand."
            if change == "date":
                proof = (
                    f"Order: ORD-042\nSKU: LYN-02\nDate: {record['created'][:10]}\nDate: 1/1/2020"
                )
                db.execute("UPDATE cases SET invoice=? WHERE id=?", (proof.encode(), case["id"]))
            store.save_case(db, case["id"], record)
        before = remaining(client)
        result = act(client, case, "approve")
        assert result.status_code == (200 if change == "none" else 409)
        assert remaining(client) == before - int(change == "none")


def test_last_part_is_reserved_only_once(client):
    for n in range(remaining(client) - 1):
        assert act(client, create(client, f"ORDER-{n}"), "approve").status_code == 200
    cases = [create(client, f"LAST-{n}") for n in range(2)]
    with ThreadPoolExecutor(max_workers=2) as pool:
        statuses = list(pool.map(lambda case: act(client, case, "approve").status_code, cases))
    assert sorted(statuses) == [200, 409]
    assert remaining(client) == 0
    assert create(client)["status"] == "Escalated"


def test_invalid_upload(client):
    for photo, status in [(b"oops", 422), (b"x" * (4 * 1024 * 1024 + 1), 413)]:
        response = client.post(
            "/api/cases", data={**FORM, "order": "O-123"}, files={"photo": ("photo.jpg", photo)}
        )
        assert response.status_code == status
    assert client.get("/api/workspace").json()["cases"] == []


def test_preview_and_save_items_without_using_predictions_for_approval(client, monkeypatch):
    # Keep the test independent of locally trained weights and private training documents.
    def pages(raw, *, require_text):
        assert raw == b"%PDF-fixture" and not require_text
        return [
            invoice_items.Page(
                [
                    invoice_items.Span("Model: LYN-02", 45, 100, 11, True),
                    invoice_items.Span(f"Desk with {finish} finish", 150, 100, 11, False),
                ],
                600,
                800,
                "Order ID: ORD-123\nDate: 2026-01-01",
            )
            for finish in ("oak", "walnut")
        ]

    monkeypatch.setattr(invoice_items, "read_pages", pages)
    # A single description leaf exercises the real span pairing on both pages.
    monkeypatch.setattr(
        invoice_items, "load_model", lambda: {"trees": [[[0, 0, 1]]], "threshold": 0.8}
    )
    files = {"invoice": ("fixture.pdf", b"%PDF-fixture")}
    response = client.post("/api/invoices/extract", files=files)
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    bill = response.json()
    assert bill["items"] == [
        {"model_number": "LYN-02", "description": "Desk with oak finish", "page": 1},
        {"model_number": "LYN-02", "description": "Desk with walnut finish", "page": 2},
    ]
    assert not bill["needs_review"] and bill["order"] == "ORD-123"
    assert bill["product"] is None
    assert client.get("/api/workspace").json()["cases"] == []
    case = client.post("/api/cases", data={**FORM, "order": "ORD-123"}, files=files).json()
    assert case["invoice"] == bill
    assert act(client, case, "approve").status_code == 409
    assert client.get("/api/workspace").json()["cases"][0]["invoice"] == bill

    path = f"/api/cases/{case['id']}/evidence"
    other = {"invoice": ("proof.txt", "Order: ORD-123")}
    changed = client.post(path, data={"version": case["version"]}, files=other).json()
    assert changed["invoice"]["items"] == []
    restored = client.post(path, data={"version": changed["version"]}, files=files).json()
    assert restored["invoice"] == bill


def test_uncertain_line_warns_even_when_item_counts_match():
    page = invoice_items.Page(
        [
            invoice_items.Span("AX-42", 40, 100, 11, True),
            invoice_items.Span("Solid wood table", 100, 100, 10, False),
            invoice_items.Span("with an extension", 100, 112, 10, False),
        ],
        600,
        800,
    )
    scores = [(0, 1, 0), (0, 0, 1), (0.52, 0, 0.48)]
    items, review = invoice_items.pair_items(page, scores, 0.5, 1)
    assert review
    assert items == [{"page": 1, "model_number": "AX-42", "description": "Solid wood table"}]


def test_item_model_unavailable_preserves_header(client, monkeypatch):
    page = invoice_items.Page(
        [invoice_items.Span("Table", 10, 20, 9, False)], 612, 792, "SKU: AAR-01"
    )
    monkeypatch.setattr(invoice_items, "read_pages", lambda *args, **kwargs: [page])

    def missing():
        raise FileNotFoundError("private local path")

    monkeypatch.setattr(invoice_items, "load_model", missing)
    result = client.post("/api/invoices/extract", files={"invoice": ("bill.pdf", b"%PDF-test")})
    assert result.status_code == 200
    bill = result.json()
    assert bill["items"] == [] and bill["needs_review"]
    assert bill["product"] == "AAR-01" and "unavailable" in bill["item_note"]
    assert "private local path" not in result.text


def test_preview_handles_scans_and_invalid_pdfs(client):
    def preview(raw):
        return client.post("/api/invoices/extract", files={"invoice": ("bill.pdf", raw)})

    writer = PdfWriter()
    writer.add_blank_page(width=612, height=792)
    buffer = BytesIO()
    writer.write(buffer)
    bill = preview(buffer.getvalue()).json()
    assert bill["items"] == [] and bill["needs_review"]
    assert bill["method"] == "PDF + OCR"
    assert "clearer scan" in bill["item_note"]
    assert preview(b"%PDF-damaged").status_code == 422
    assert preview(b"x" * (4 * 1024 * 1024 + 1)).status_code == 413
    assert preview(b"").status_code == 413
    assert client.get("/api/workspace").json()["cases"] == []


def test_missing_proof_and_escalation(client):
    case = client.post("/api/cases", data={**FORM, "order": "O-123"}).json()
    assert case["status"] == "Needs info"
    assert act(client, case, "approve").status_code == 409
    waiting = act(client, case, "request").json()
    assert waiting["status"] == "Waiting"
    assert act(client, waiting, "escalate").status_code == 409
    escalated = act(client, waiting, "escalate", "Invoice lost").json()
    assert act(client, escalated, "approve").status_code == 409
    assert act(client, escalated, "close", "Handled by supervisor").json()["status"] == "Closed"


def test_edit_is_audited_and_persisted(tmp_path):
    path = tmp_path / "workspace.db"
    with TestClient(create_app(path, seed=False)) as client:
        case = create(client)
        assert act(client, case, "save_reply", "Please confirm the address.").status_code == 200
        assert act(client, case, "approve").status_code == 409
    with TestClient(create_app(path, seed=False)) as client:
        saved = client.get("/api/workspace").json()["cases"][0]
        assert saved["reply"] == "Please confirm the address."
        assert saved["events"][-1]["title"] == "Reply edited"
        assert client.get("/api/cases/1/files/invoice").content.startswith(b"Order:")


@pytest.mark.skipif(not vision.ready(), reason="Run python -m server.download for local CLIP")
def test_clip_flags_the_split_but_not_the_chair():
    folder = Path(__file__).parents[1] / "web/public/products"
    assert (
        vision.inspect_photo(clean_image((folder / "split.webp").read_bytes())).result == "damage"
    )
    assert (
        vision.inspect_photo(clean_image((folder / "chair.webp").read_bytes())).result == "unclear"
    )


def test_followup_preserves_case_and_checks_version(client):
    case = client.post("/api/cases", data={**FORM, "order": "ORD-119"}).json()
    waiting = act(client, case, "request").json()
    path = f"/api/cases/{case['id']}/evidence"
    bill = f"Order ID: ORD-119\nSKU: LYN-02\nDate: {case['created'][:10]}"
    files = {"invoice": ("bill.txt", bill)}
    assert client.post(path, data={"version": 1}, files=files).status_code == 409
    assert client.post(path, data={"version": waiting["version"]}).status_code == 422
    result = client.post(path, data={"version": waiting["version"]}, files=files).json()
    assert result["status"] == "In review"
    assert result["id"] == case["id"]
    assert result["events"][:-1] == waiting["events"]
    assert "invoice" in result["events"][-1]["detail"]
    approved = act(client, result, "approve").json()
    assert client.post(path, data={"version": approved["version"]}, files=files).status_code == 409
