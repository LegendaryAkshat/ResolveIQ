"""Fixed invoice cases for the Day 3 comparison."""

from datetime import date
from unittest.mock import Mock

import pytest
from PIL import Image

from server import invoice_ocr
from server.invoice import read_invoice

PURCHASE = date(2026, 12, 23)


@pytest.mark.parametrize(
    "value,expected,conflict",
    [
        ("2026-12-23", PURCHASE, False),
        ("2026/12/23", PURCHASE, False),
        ("23/12/2026", PURCHASE, False),
        ("12/23/2026", PURCHASE, False),
        ("23-12-2026", PURCHASE, False),
        ("23 Dec 2026", PURCHASE, False),
        ("December 23, 2026", PURCHASE, False),
        ("2026-12-23\nInvoice Date: 23 December 2026", PURCHASE, False),
        ("2026-12-23\nDate: 1/1/2020", None, True),
        ("2026-12-23\nDate: 01 Jan 2020", None, True),
        ("2026-12-23\nDate: blurred", None, True),
        ("2026-12-23\nDate: 2026-12-24 11:00", None, True),
        ("2026-12-23\nPayment Date: 01 Jan 2020", PURCHASE, False),
        ("1/2/2026", None, False),
        ("2026-12-23\nInvoice Date:\n23/12/2026", PURCHASE, False),
        ("03/04/2026", None, False),
        ("31/02/2026", None, False),
        ("2024-02-29", date(2024, 2, 29), False),
        ("2026-12-23\nInvoice Date: 23/12/2026", PURCHASE, False),
        ("2026-12-23\nInvoice Date: 24/12/2026", None, True),
        ("2026-12-23\nOrder Date: 03/04/2026", None, True),
        ("2026-12-23\nDate: 2026-12-24", None, True),
    ],
)
def test_invoice_dates(value, expected, conflict):
    raw = f"Order ID: ORD-123\nSKU: AAR-01\nPurchase Date: {value}".encode()
    bill, _, _ = read_invoice(raw, "receipt.txt")
    assert bill.purchased == expected
    assert bill.conflicts == (["purchased"] if conflict else [])
    assert (bill.order, bill.product) == ("ORD-123", "AAR-01")


@pytest.mark.parametrize("extra,field", [("Order # ORD-456", "order"), ("SKU: AAR-02", "product")])
def test_duplicate_fields(extra, field):
    raw = f"Order ID: ORD-123\nSKU: AAR-01\nDate: 2026-12-23\n{extra}".encode()
    bill, _, _ = read_invoice(raw, "receipt.txt")
    assert getattr(bill, field) is None
    assert bill.conflicts == [field]


@pytest.mark.parametrize("confidence,accepted", [(0.64, False), (0.65, True), (0.99, True)])
def test_rapid_line_threshold(monkeypatch, confidence, accepted):
    box = [(0, 0), (100, 0), (100, 20), (0, 20)]
    reader = Mock(return_value=([(box, "Order ID: ORD-123", confidence)], None))
    monkeypatch.setattr(invoice_ocr, "ocr_reader", lambda: reader)
    with Image.new("RGB", (120, 120)) as image:
        assert bool(invoice_ocr._rapid_lines(image)) is accepted
