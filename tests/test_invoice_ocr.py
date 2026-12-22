from io import BytesIO

import pytest
from PIL import Image
from pypdf import PdfWriter

from server import invoice_items, invoice_ocr
from server.invoice import read_invoice
from server.invoice_items import Page, Span


@pytest.fixture
def local_model(monkeypatch):
    # A deterministic classifier keeps tests independent of private model weights.
    monkeypatch.setattr(
        invoice_items, "load_model", lambda: {"trees": [[[1, 0, 0]]], "threshold": 0.5}
    )


def labeled_page(code):
    return Page(
        [
            Span(f"Model: {code}", 40, 100, 9, False),
            Span("Description: Desk lamp", 40, 119, 9, False),
        ],
        612,
        792,
        ocr=True,
    )


def test_mixed_pdf_only_renders_scans_in_place(monkeypatch, local_model):
    native = Page([Span("Header", 45, 100, 10, False)], 600, 800, "Order: ORD-123")
    stamp = Page([Span("Page 3", 50, 740, 8, False)], 600, 800, has_scan=True)
    pages = [native, Page([], 600, 800), stamp]
    monkeypatch.setattr(invoice_items, "read_pages", lambda *args, **kwargs: pages)
    rendered = []

    def render(raw, index):
        rendered.append(index)
        return Image.new("RGB", (100, 120))

    monkeypatch.setattr(invoice_ocr, "render_page", render)
    monkeypatch.setattr(
        invoice_ocr, "recognize", lambda image: labeled_page(f"SKU-{len(rendered)}")
    )
    bill, data, kind = read_invoice(b"%PDF-test", "bill.pdf")
    assert rendered == [1, 2]
    assert data == b"%PDF-test" and kind == "pdf"
    assert [(i.page, i.model_number, i.description) for i in bill.items] == [
        (2, "SKU-1", "Desk lamp"),
        (3, "SKU-2", "Desk lamp"),
    ]
    assert bill.order == "ORD-123" and bill.product is None
    assert bill.needs_review and "OCR" in bill.item_note


def test_short_table_rows_keep_repeated_models_separate(local_model):
    page = Page(
        [
            Span("Model number", 60, 100, 9, False),
            Span("Product description", 160, 101, 9, False),
            Span("MX-202", 61, 118, 9, False),
            Span("Green chair", 160, 119, 9, False),
            Span("MX-202", 61, 130, 9, False),
            Span("Blue chair", 160, 131, 9, False),
        ],
        612,
        792,
        ocr=True,
    )
    result = invoice_items.predict([page], invoice_items.load_model())
    assert [row["description"] for row in result["items"]] == ["Green chair", "Blue chair"]


@pytest.mark.parametrize("fmt", ["PNG", "JPEG", "WEBP"])
def test_image_items_and_original_format_handling(fmt, local_model, monkeypatch):
    data = BytesIO()
    Image.new("RGB", (240, 360), "white").save(data, fmt)
    monkeypatch.setattr(invoice_ocr, "recognize", lambda image: labeled_page("MX-234"))
    bill, stored, kind = read_invoice(data.getvalue(), f"photo.{fmt}")
    assert kind == "jpg" and stored.startswith(b"\xff\xd8")
    assert bill.items[0].model_number == "MX-234" and bill.items[0].description == "Desk lamp"
    assert bill.needs_review and "OCR" in bill.method


def test_rapidocr_fallback_keeps_geometry(monkeypatch, local_model):
    async def no_language_pack(_):
        return []

    def rapid(_):
        def row(y, text):
            return [[(40, y), (300, y), (300, y + 14), (40, y + 14)], text, 0.97]

        return [row(80, "ModelAB-122"), row(112, "Description: Floor lamp")], None

    monkeypatch.setattr(invoice_ocr, "_windows_lines", no_language_pack)
    monkeypatch.setattr(invoice_ocr, "ocr_reader", lambda: rapid)
    page = invoice_ocr.recognize(Image.new("RGB", (612, 842)))
    assert invoice_items.predict([page], invoice_items.load_model())["items"] == [
        {"model_number": "AB-122", "description": "Floor lamp", "page": 1}
    ]


def test_render_error_preserves_readable_pages(monkeypatch, local_model):
    def broken(*args):
        raise RuntimeError("private file path")

    pages = [labeled_page("MX-22"), Page([], 600, 800)]
    monkeypatch.setattr(invoice_items, "read_pages", lambda *args, **kwargs: pages)
    monkeypatch.setattr(invoice_ocr, "render_page", broken)
    bill, _, _ = read_invoice(b"%PDF-test", "bill.pdf")
    assert bill.items[0].model_number == "MX-22"
    assert bill.needs_review and "could not read" in bill.item_note
    assert "private file path" not in bill.item_note


def test_render_is_bounded_and_rejects_long_documents():
    writer = PdfWriter()
    for _ in range(4):
        writer.add_blank_page(width=4800, height=6200)
    data = BytesIO()
    writer.write(data)
    with invoice_ocr.render_page(data.getvalue(), 0) as image:
        assert max(image.size) <= invoice_ocr.MAX_SIDE
    with pytest.raises(ValueError, match="three pages"):
        read_invoice(data.getvalue(), "over-limit.pdf")
