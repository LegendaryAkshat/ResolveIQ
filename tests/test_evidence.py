from datetime import date
from io import BytesIO

import pytest
from PIL import Image

from server.invoice import clean_image, parse_invoice, read_invoice
from server.vision import inspect_photo


def test_labeled_fields():
    bill, data, kind = read_invoice(
        b"Order ID: or-1842\nSKU: aar-01\nDate: 2026-12-01", "order.txt"
    )
    assert bill.order == "OR-1842"
    assert bill.product == "AAR-01"
    assert bill.purchased == date(2026, 12, 1)
    assert data and kind == "txt"


def test_conflicting_values_are_not_guessed():
    bill = parse_invoice("SKU: ONE\nSKU: TWO\nOrder # ORD-13\nOrder # ORD-14\nDate: 2026-02-30")
    assert not any([bill.product, bill.order, bill.purchased])


def test_corrupt_files():
    with pytest.raises(ValueError):
        read_invoice(b"%PDF-damaged", "invoice.pdf")
    with pytest.raises(ValueError):
        clean_image(b"not an image")


def test_incomplete_pdf_is_rejected_without_parser_warnings(caplog):
    with pytest.raises(ValueError, match="unlocked PDF"):
        read_invoice(b"%PDF-1.7\n1 0 obj\n", "incomplete.pdf")
    assert not caplog.records


def test_missing_model_fails_closed(monkeypatch):
    monkeypatch.setattr("server.vision.ready", lambda: False)
    buffer = BytesIO()
    Image.new("RGB", (200, 200)).save(buffer, "PNG")
    assert inspect_photo(clean_image(buffer.getvalue())).result == "unavailable"
