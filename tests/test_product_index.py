import json
from io import BytesIO

import numpy as np
import pytest
from PIL import Image

from server import invoice_items, invoice_ocr, vision
from server.import_catalog import import_catalog
from server.invoice import read_invoice
from server.product_index import ProductIndex, catalog
from tests.client import TestClient, create_app

PHOTO = "e" * 64
SHARED = "b" * 64
SKU = "SHELF-404-GR"
PROOF = "Order ID: ORD-309\nDate: 2026-01-01\nSKU: " + SKU


@pytest.fixture
def index(tmp_path, monkeypatch):
    products = [
        {"sku": SKU, "name": "Green shelf", "upc": "012345678901", "images": [PHOTO, SHARED]},
        {"sku": "SHELF-404", "name": "Oak shelf", "upc": "012345678902", "images": [SHARED]},
        {"sku": "TABLE-21 N", "name": "Table", "upc": "012345678903", "images": ["missing"]},
        {"sku": "TABLE-21N", "name": "Table kit", "upc": "012345678904"},
    ]
    (tmp_path / "products.json").write_text(json.dumps(products))
    photos = tmp_path / "images"
    photos.mkdir()
    for key in (PHOTO, SHARED):
        Image.new("RGB", (90, 90)).save(photos / f"{key}.jpg")
    monkeypatch.setenv("RESOLVEIQ_CATALOG", str(tmp_path))
    catalog.cache_clear()
    yield catalog()
    catalog.cache_clear()


def test_no_catalog_is_optional(tmp_path):
    assert ProductIndex(tmp_path).match(PROOF) == []


def test_import_preserves_aspect_ratio_and_does_not_replace_good_index_on_error(tmp_path):
    manifest = tmp_path / "inventory.csv"
    output = tmp_path / "out"
    Image.new("RGBA", (1000, 500), (0, 0, 255, 0)).save(tmp_path / "test.png")
    rows = "sku,name,upc,photo\nB-100,Blue chair,012345678901,test.png\n"
    rows += "B-101,Red chair,012345678902,\n"
    manifest.write_text(rows)
    assert import_catalog(manifest, tmp_path, output) == 2
    index = ProductIndex(output)
    (match,) = index.match("UPC 012345678901")
    with Image.open(index.photos[match.images[0]]) as photo:
        assert photo.size == (720, 360)
        assert photo.getpixel((0, 0)) == (255, 255, 255)
    assert index.match("B-101")[0].images == []
    manifest.write_text(rows + "B-102,Black chair,012345678903,../test.png\n")
    with pytest.raises(ValueError, match="filename"):
        import_catalog(manifest, tmp_path, output)
    assert ProductIndex(output).products == index.products


def test_keep_variants_distinct_and_reject_shared_or_missing_images(index):
    text = "SKU: shelf‑404-gr\nModel SHELF-404\nUPC 012345678901\nTABLE-21 N\nTABLE-21N"
    found = index.match(text)
    assert [m.sku for m in found] == [SKU, "SHELF-404", "TABLE-21 N", "TABLE-21N"]
    assert [m.images for m in found] == [[PHOTO], [], [], []]
    assert index.match("TABLE21N") == []


@pytest.mark.parametrize(
    "text",
    [
        "Model SHELF-404-BL",
        "SHELF-404-GR-PLUS",
        "SHELF-404-GR_12",
        "KIT/SHELF-404",
        "Order ID: SHELF-404",
        "Order No.\nSHELF-404",
        "Invoice #: 012345678901",
        "A green shelf with no model number",
        "Model SHELF-4O4-GR",
    ],
)
def test_no_prefix_description_or_order_matches(index, text):
    assert index.match(text) == []


def test_unique_formatting_variations_and_barcode(index):
    for code in ["SHELF404GR", "shelf - 404 - gr", "012345678901"]:
        assert [m.sku for m in index.match(code)] == [SKU]
    assert index.match("012345678901")[0].via == "UPC"
    assert index.match("SHELF404GR")[0].via == "Formatted SKU"


def test_split_scanned_cell_is_never_auto_selected(index):
    for line in ("Model: SHELF-4 O4-GR", "SHELF-40 4-GR", "UPC: 0123 4567 8901"):
        (match,) = index.match(line, ocr=True)
        assert (match.sku, match.via) == (SKU, "Check OCR")
    assert index.match("Model: SHELF-4 O4-GR\n" + SKU, ocr=True)[0].via == "SKU"
    assert index.match("Unrelated words SHELF-4 O4-GR in a sentence", ocr=True) == []


def test_double_strokes_and_ambiguous_ocr_codes(tmp_path):
    products = [
        {"sku": "DESKS-11-G", "name": "Desk", "upc": "012345678905"},
        {"sku": "CHAIR-10-W", "name": "Chair", "upc": "012345678906"},
        {"sku": "CHAIR-1O-W", "name": "Other chair", "upc": "012345678907"},
    ]
    (tmp_path / "products.json").write_text(json.dumps(products))
    index = ProductIndex(tmp_path)
    (match,) = index.match("DESKS-I I-G", ocr=True)
    assert (match.sku, match.via) == ("DESKS-11-G", "Check OCR")
    assert index.match("CHAIR-IO-W", ocr=True) == []


def test_ocr_correction_is_suggested_only_and_preserves_original(index, monkeypatch):
    original = "SHELF-4O4-GR"
    page = invoice_items.Page([], 100, 100, f"Order D: ORD-3O9\nSKU: {original}", ocr=True)
    monkeypatch.setattr(invoice_ocr, "read_image", lambda image: page)
    data = BytesIO()
    Image.new("RGB", (96, 96)).save(data, "PNG")
    bill, _, _ = read_invoice(data.getvalue(), "receipt.png")
    assert bill.order == "ORD-3O9" and bill.product == original
    assert bill.needs_review
    (match,) = bill.catalog_matches
    assert (match.sku, match.code, match.via) == (SKU, original, "Check OCR")
    assert index.match("SHELF-4O4-6R", ocr=True) == []


def test_pdf_model_without_description_and_upc_on_second_page(index, monkeypatch):
    pages = [
        invoice_items.Page([invoice_items.Span(SKU, 10, 20, 8, False)], 300, 400, f"Model {SKU}"),
        invoice_items.Page([], 300, 400, "UPC 012345678902"),
    ]
    monkeypatch.setattr(invoice_items, "read_pages", lambda *args, **kwargs: pages)
    monkeypatch.setattr(invoice_ocr, "render_page", lambda *_: Image.new("RGB", (96, 96)))
    monkeypatch.setattr(invoice_ocr, "recognize", lambda _: pages[1])
    bill, _, _ = read_invoice(b"%PDF-mocked", "scan.pdf")
    assert [m.sku for m in bill.catalog_matches] == [SKU, "SHELF-404"]
    assert bill.product is None and bill.needs_review


@pytest.mark.parametrize("text", [None, "Order ID: ORD-309", "SKU: SHELF-404"])
def test_lab_requires_an_invoice_matching_the_selected_merchant_product(
    index, tmp_path, monkeypatch, text
):
    def unexpected_photo_analysis(*args):
        pytest.fail("A mismatched merchant product must stop before photo analysis")

    monkeypatch.setattr(vision, "inspect_photo", unexpected_photo_analysis)
    form = dict(order="ORD-309", product=SKU, complaint="Missing bolts", reported="2026-01-02")
    files = {"invoice": ("receipt.txt", text)} if text else None
    with TestClient(create_app(tmp_path / "test.db", seed=False)) as client:
        result = client.post("/api/lab/run", data=form, files=files)
        assert result.status_code == 422
        assert "attached invoice" in result.json()["detail"]
        assert client.get("/api/workspace").json()["cases"] == []


def test_preview_case_and_lab_resolve_same_product_without_approving(index, tmp_path):
    form = dict(customer="Demo User", order="ORD-309", product=SKU, complaint="Missing bolts")
    files = {"invoice": ("receipt.txt", PROOF)}
    with TestClient(create_app(tmp_path / "test.db", seed=False)) as client:
        preview = client.post("/api/invoices/extract", files=files).json()
        assert preview["catalog_matches"][0]["images"] == [PHOTO]
        assert client.get("/api/catalog/images/" + PHOTO).headers["content-type"] == "image/jpeg"
        for key in [SHARED, "products.json", "a" * 64]:
            assert client.get("/api/catalog/images/" + key).status_code == 404
        lab = client.post("/api/lab/run", data=dict(form, reported="2026-01-02"), files=files)
        assert lab.json()["invoice"] == preview
        assert lab.json()["finding"]["outcome"] == "refer"
        report = lab.json()["finding"]["report"]
        assert report["sources"] == []
        assert [s["stage"] for s in report["steps"]] == ["Catalog", "Invoice", "Decision"]
        assert "Warranty §" not in lab.text
        assert client.post("/api/cases", data=form).status_code == 422
        assert not client.get("/api/workspace").json()["cases"]
        case = client.post("/api/cases", data=form, files=files).json()
        assert case["status"] == "Escalated" and case["finding"]["part"] is None
        assert client.get("/api/workspace").json()["cases"][0]["invoice"] == preview
        approval = client.post("/api/cases/1/actions", json={"action": "approve", "version": 1})
        assert approval.status_code == 409
        conflicting = {"invoice": ("other.txt", PROOF.replace(SKU, "LYN-02\nModel " + SKU))}
        case = client.post("/api/cases", data=dict(form, product="LYN-02"), files=conflicting)
        assert case.json()["status"] == "Escalated"


@pytest.mark.parametrize(
    "signal,similarity,expected",
    [
        ("unrelated", 0.74, "uncertain"),
        ("intact", 0.88, "uncertain"),
        ("unrelated", 0.35, "mismatch"),
        ("intact", 0.35, "mismatch"),
    ],
)
def test_merchant_catalog_conflicts_need_review(index, monkeypatch, signal, similarity, expected):
    monkeypatch.setattr(vision, "reference_vector", lambda _: np.array([similarity, 0]))
    logits = dict.fromkeys(vision.PROMPTS, 0.0)
    logits["table"] = 30
    photo = vision.Photo(signal=signal)
    vision.compare(np.array([1.0, 0.0]), SKU, photo, logits)
    vision.confirm_damage(photo, SKU)
    assert photo.comparison == expected
    assert photo.result == "unclear"
    if expected == "uncertain":
        assert photo.signal != "unrelated"
        assert "disagree" in photo.detail


def test_merchant_photo_uses_best_view_and_stays_in_review(index, tmp_path, monkeypatch):
    second = "a" * 64
    index.photos[second] = tmp_path / "alternate.jpg"
    index.photos[second].write_bytes(index.photos[PHOTO].read_bytes())
    index.products[SKU].images.append(second)
    logits = dict.fromkeys([*vision.EVIDENCE, *vision.CATEGORIES], 0.0)
    logits["crack"] = 31
    monkeypatch.setattr(vision, "ready", lambda: True)
    monkeypatch.setattr(vision, "predict_defect", lambda vector: ("break", 0.6))
    monkeypatch.setattr(vision, "encode", lambda image: (logits, np.array([1.0, 0.0])))
    monkeypatch.setattr(vision.surfaces, "measure", lambda scene, detail: None)
    monkeypatch.setattr(
        vision,
        "reference_vector",
        lambda path: np.array([1.0, 0.0]) if path == index.photos[second] else np.array([0.0, 1.0]),
    )
    raw = (vision.PUBLIC / "inspection/shelf.webp").read_bytes()
    form = dict(customer="Demo User", order="ORD-309", product=SKU, complaint="Broken shelf panel")
    files = {"invoice": ("receipt.txt", PROOF), "photo": ("claim.webp", raw)}
    with TestClient(create_app(tmp_path / "test.db", seed=False)) as client:
        case = client.post("/api/cases", data=form, files=files).json()
        assert case["photo"]["reference"] == "/api/catalog/images/" + second
        assert case["photo"]["compared"] == 2
        preview = client.post(
            "/api/lab/photo", data={"product": SKU}, files={"photo": files["photo"]}
        )
        assert preview.headers["cache-control"] == "no-store"
        assert preview.json() == case["photo"]
        for sku, data in [(SKU, b"broken"), ("UNKNOWN", raw)]:
            assert (
                client.post(
                    "/api/lab/photo", data={"product": sku}, files={"photo": ("attachment", data)}
                ).status_code
                == 422
            )
        assert len(client.get("/api/workspace").json()["cases"]) == 1
        assert case["finding"]["outcome"] == "refer"
        assert case["finding"]["checks"][-1]["source"] == "Photo evidence"
        assert client.get("/api/workspace").json()["cases"][0]["photo"] == case["photo"]
    absent = vision.inspect_photo(raw, "SHELF-404")
    assert absent.comparison == "unavailable" and absent.result == "unclear"
