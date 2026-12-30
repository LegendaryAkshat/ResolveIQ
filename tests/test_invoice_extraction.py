from datetime import date
from io import BytesIO
from pathlib import Path

import pytest
from PIL import Image
from pypdf import PdfReader, PdfWriter

from server import invoice_items, invoice_ocr
from server.invoice import parse_invoice, read_invoice
from server.invoice_items import Page, Span

CHAIRS = Path(__file__).resolve().parents[1] / "web" / "public" / "samples" / "chairs.pdf"


@pytest.mark.parametrize("degrees", [90, 180, 270])
def test_rotated_invoice_keeps_text_and_page_dimensions(degrees):
    writer = PdfWriter()
    page = writer.add_page(PdfReader(CHAIRS).pages[0])
    page.rotate(degrees)
    data = BytesIO()
    writer.write(data)
    [parsed] = invoice_items.read_pages(data.getvalue())
    assert "MX-202" in parsed.text
    size = (float(page.cropbox.width), float(page.cropbox.height))
    assert (parsed.width, parsed.height) == pytest.approx(size if degrees == 180 else size[::-1])


def test_date_joined_by_a_pdf_text_layer_still_requires_a_month_name():
    assert parse_invoice("InvoiceDate\n12Nov2024").purchased == date(2024, 11, 12)
    assert parse_invoice("InvoiceDate\n12112024").purchased is None
    assert parse_invoice("InvoiceDate\n12Nov2024\nDate: 2024-10-15").purchased is None


def test_bundled_model_recognizes_an_unlabeled_item():
    # No column headings or label shortcuts here. Exercise the shipped classifier.
    description = "Solid wood dining chair with a light oak finish and black steel legs."
    page = Page([Span("ASH-724", 45, 200, 9, True), Span(description, 45, 215, 9, False)], 612, 792)
    result = invoice_items.predict([page], invoice_items.load_model())
    assert result["items"] == [{"model_number": "ASH-724", "description": description, "page": 1}]


@pytest.mark.parametrize("format", ["text", "PNG", "PDF"])
def test_same_invoice_as_text_pdf_image_and_scan(format):
    data = CHAIRS.read_bytes()
    if format != "text":
        buffer = BytesIO()
        with invoice_ocr.render_page(data, 0) as image:
            image.save(buffer, format)
        data = buffer.getvalue()

    bill, _, _ = read_invoice(data, "chairs.png" if format == "PNG" else "chairs.pdf")
    assert bill.order == "ORD-48291"
    assert bill.purchased == date(2026, 12, 13)
    assert bill.product is None  # Item codes cannot establish the order's SKU.
    assert [(item.model_number, item.description, item.page) for item in bill.items] == [
        ("MX-202", "Green chair", 1),
        ("MX-204", "Blue chair", 1),
    ]
    assert bill.needs_review == (format != "text")


@pytest.mark.parametrize("ocr", [False, True])
def test_explicit_description_has_priority_over_classifier(ocr):
    page = Page(
        [
            Span("Model: AAR-01", 50, 150, 12, False),
            Span("Description: Aarhus Dining Chair", 50, 175, 12, False),
        ],
        612,
        792,
        ocr=ocr,
    )
    items, review = invoice_items.pair_items(page, [(1, 0, 0)] * 2, 0.5, 1)
    assert not review
    assert items == [{"model_number": "AAR-01", "description": "Aarhus Dining Chair", "page": 1}]


@pytest.mark.parametrize("label", ["Order II):", "Order 1D:", "Order lD:", "OrderID:"])
def test_ocr_repairs_only_the_label(monkeypatch, label):
    data = BytesIO()
    Image.new("RGB", (120, 120), "white").save(data, "PNG")
    page = Page([], 120, 120, f"{label} ORD-OI10\nSKU: AAR-01\nDate: 2026-12-13", ocr=True)
    monkeypatch.setattr(invoice_ocr, "read_image", lambda image: page)
    bill, _, _ = read_invoice(data.getvalue(), "order.png")
    assert bill.order == "ORD-OI10"
    assert bill.product == "AAR-01"
    assert bill.purchased == date(2026, 12, 13)
    assert bill.needs_review


def test_conflicting_order_on_scanned_page_stays_unverified(monkeypatch):
    pdf = PdfWriter(clone_from=CHAIRS)
    pdf.add_blank_page(width=612, height=792)
    buffer = BytesIO()
    pdf.write(buffer)
    text = "Order II): ORD-99999"
    scan = Page([Span(text, 45, 60, 12, False)], 612, 792, text, ocr=True)
    monkeypatch.setattr(invoice_ocr, "recognize", lambda image: scan)
    bill, _, _ = read_invoice(buffer.getvalue(), "mixed.pdf")
    assert bill.order is None
    assert bill.needs_review
    assert len(bill.items) == 2


def test_order_parser_requires_a_complete_value():
    assert parse_invoice("Order No. ORD-48291").order == "ORD-48291"
    assert parse_invoice("Order ID:\r\nORD-48291").order == "ORD-48291"
    assert parse_invoice("Order II): ORD-48291").order is None
    assert parse_invoice("Order ID: ORD-48291/2").order is None
    assert parse_invoice("Order Date: 2026-12-13").order is None
    assert parse_invoice("Order ID:\nSKU: AAR-01").order is None


@pytest.mark.parametrize("heading", ["Summary", "Details", "Status", "History"])
def test_document_headings_are_not_order_ids(heading):
    assert parse_invoice(f"Order {heading}").order is None
    bill = parse_invoice(f"Order {heading}\nOrder # TEST-118\nOrder {heading}")
    assert bill.order == "TEST-118"
    assert not bill.conflicts


@pytest.mark.parametrize(
    "line",
    [
        "Order placed April 18, 2026 ~~ Order # TEST-118",
        "Order placed: April 18, 2026   |   Order ID: TEST-118",
        "Order date: 18/04/2026 Order number: TEST-118",
        "Order placed\nApril 18, 2026\nOrder No. TEST-118",
        "Order # TEST-118\nOrder Placed April 18, 2026",
    ],
)
def test_order_summary_extracts_only_the_labeled_fields(line):
    bill = parse_invoice(f"Order Summary\n{line}\nOrder Summary\nDelivered April 21, 2026")
    assert bill.order == "TEST-118"
    assert bill.purchased == date(2026, 4, 18)
    assert bill.product is None
    assert not bill.conflicts


def test_receipt_headings_do_not_hide_conflicting_or_incomplete_values():
    text = "Order Summary\nOrder placed April 18, 2026 ~~ Order # TEST-118"
    bill = parse_invoice(text + "\nOrder # TEST-119\nPurchase date: 2026-04-19")
    assert bill.order is None and bill.purchased is None
    assert set(bill.conflicts) == {"order", "purchased"}
    assert parse_invoice(text + "/2").order is None
    assert parse_invoice("Order placed 04/05/2026").purchased is None
    assert parse_invoice("Order ID: SUMMARY").order == "SUMMARY"
    assert parse_invoice("Order placed").order is None
    assert parse_invoice("Shipping date: 18/04/2026").purchased is None


@pytest.mark.parametrize(
    "value, expected",
    [
        ("OrderplacedSeptember25,2026", date(2026, 9, 25)),
        ("OrderPlacedApr9,2026", date(2026, 4, 9)),
        ("OrderplacedFebruary29,2025", None),
        ("Orderplaced03/04/2026", None),
        ("OrderplacedJuly10,2026extra", None),
        ("DeliveredJuly10,2026", None),
    ],
)
def test_ocr_joined_date_is_validated_as_a_calendar_date(monkeypatch, value, expected):
    text = f"Order Summary\nOrder#TEST-118\n{value}"
    page = Page([], 300, 400, text, ocr=True)
    monkeypatch.setattr(invoice_ocr, "read_image", lambda image: page)
    buffer = BytesIO()
    Image.new("RGB", (96, 96)).save(buffer, "PNG")
    bill, _, _ = read_invoice(buffer.getvalue(), "order.png")
    assert bill.order == "TEST-118"
    assert bill.purchased == expected
