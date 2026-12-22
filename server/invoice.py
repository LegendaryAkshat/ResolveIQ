"""Read fields conservatively. An ambiguous receipt is a reason to ask for help."""

import logging
import re
from datetime import date
from io import BytesIO

from PIL import Image, ImageOps, UnidentifiedImageError

from . import invoice_items, invoice_ocr
from .models import Invoice, InvoiceField, InvoiceItem
from .product_index import catalog

MAX_FILE_BYTES = 4 * 1024 * 1024


def clean_image(raw: bytes) -> bytes:
    try:
        with Image.open(BytesIO(raw), formats=["JPEG", "PNG", "WEBP"]) as image:
            if image.width * image.height > 16_000_000 or min(image.size) < 64:
                raise ValueError("Use an image between 64 pixels per side and 16 megapixels.")
            image.thumbnail((2000, 2000))
            output = BytesIO()
            ImageOps.exif_transpose(image).convert("RGB").save(output, "JPEG", quality=93)
            return output.getvalue()
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
        raise ValueError("Use a readable JPEG, PNG or WebP image.") from exc


def parse_invoice(text: str, method: str = "Text") -> Invoice:
    # Allow a value on the next line, but never match a prefix of an unreadable ID.
    lines = text.upper().replace("\r\n", "\n")

    conflicts: list[InvoiceField] = []

    def unique(field: InvoiceField, label: str, value: str) -> str | None:
        separator = r"(?=[ \t:#\n-])[ \t:#-]*(?:\n[ \t]*)?"
        pattern = rf"^[ \t]*{label}{separator}({value})[ \t]*$"
        matches = set(re.findall(pattern, lines, flags=re.MULTILINE))
        if len(matches) > 1:
            conflicts.append(field)
        return matches.pop() if len(matches) == 1 else None

    order = unique(
        "order",
        r"ORDER(?:[ \t]*(?:ID|NO\.?|NUMBER))?",
        r"(?!(?:NUMBER|DATE)\b)[A-Z0-9][A-Z0-9-]{2,31}",
    )
    product = unique("product", r"(?:PRODUCT[ \t]*)?SKU", r"[A-Z0-9][A-Z0-9-]{1,31}")
    value = unique("purchased", r"(?:(?:PURCHASE|INVOICE|ORDER)[ \t]*)?DATE", r"\d{4}-\d{2}-\d{2}")
    try:
        purchased = date.fromisoformat(value) if value else None
    except ValueError:
        purchased = None
    return Invoice(
        order=order,
        product=product,
        purchased=purchased,
        method=method,
        conflicts=conflicts,
        catalog_matches=catalog().match(text, ocr="OCR" in method),
    )


def _ocr_header(text: str) -> str:
    # OCR can drop the I or split D into two glyphs. Only repair the label.
    label = r"(?im)^[ \t]*order(?:[ \t]+d|[ \t]*[i1l](?:d|[i1l]\)))(?=[ \t]*[:#])"
    return re.sub(label, "Order ID", text)


def extract_items(
    bill: Invoice, pages: list[invoice_items.Page], *, failed: bool = False
) -> Invoice:
    """Only item fields come from predictions. Never substitute a model number for the SKU."""
    bill.needs_review = True
    if failed:
        bill.item_note = "OCR could not read every page. Check the original or try a clearer scan."
    if not any(page.spans for page in pages):
        bill.item_note = (
            bill.item_note or "No readable text found. Try a clearer scan or a searchable PDF."
        )
        return bill
    # Pairing examines candidate combinations. Bound the work on very dense pages.
    if any(
        len(page.spans) > invoice_ocr.MAX_LINES or page.width <= 0 or page.height <= 0
        for page in pages
    ):
        bill.item_note = "This layout is too complex to extract items. Check the original invoice."
        return bill

    try:
        result = invoice_items.predict(pages, invoice_items.load_model())
        bill.items = [InvoiceItem(**item) for item in result["items"]]
        scanned = any(page.ocr for page in pages)
        bill.needs_review = result["needs_review"] or scanned or failed
        if scanned and not failed:
            if not bill.items:
                bill.item_note = (
                    "OCR found no matching model numbers and descriptions. Try a clearer scan."
                )
            elif result["needs_review"]:
                bill.item_note = (
                    "OCR may have missed some items. Check the model numbers and descriptions."
                )
            else:
                bill.item_note = (
                    "Read with OCR. Check the order details and items against the original."
                )
    except (OSError, ValueError, TypeError, LookupError, AttributeError):
        bill.item_note = "The local item extractor is unavailable. Check the original invoice."
    return bill


def _ocr_failure(exc: Exception) -> None:
    # Native OCR and rendering libraries have different exception types. Avoid
    # logging document text or exposing paths when optional extraction fails.
    logging.getLogger(__name__).warning("Invoice OCR failed (%s)", type(exc).__name__)


def read_pdf(raw: bytes) -> Invoice:
    pages = invoice_items.read_pages(raw, require_text=False)
    # Keep both text sources so conflicting order details remain unverified.
    headers = [page.text for page in pages]
    method = "PDF"
    failed = False
    for index, page in enumerate(pages):
        if page.spans and not page.has_scan:
            continue
        method = "PDF + OCR"
        try:
            with invoice_ocr.render_page(raw, index) as image:
                scanned = invoice_ocr.recognize(image)
            if scanned.spans:
                pages[index] = scanned
                headers.append(_ocr_header(scanned.text))
            else:
                failed = True
        except Exception as exc:
            _ocr_failure(exc)
            failed = True
    bill = parse_invoice("\n\n".join(headers), method)
    return extract_items(bill, pages, failed=failed)


def read_invoice(raw: bytes, filename: str) -> tuple[Invoice, bytes, str]:
    if raw.startswith(b"%PDF-"):
        return read_pdf(raw), raw, "pdf"
    if filename.lower().endswith(".txt"):
        try:
            return parse_invoice(raw.decode("utf-8-sig")), raw, "txt"
        except UnicodeError as exc:
            raise ValueError("The text invoice must be UTF-8.") from exc

    image = clean_image(raw)
    try:
        page = invoice_ocr.read_image(image)
    except Exception as exc:
        _ocr_failure(exc)
        bill = extract_items(Invoice(method="Image OCR"), [], failed=True)
    else:
        bill = extract_items(parse_invoice(_ocr_header(page.text), "Image OCR"), [page])
    return bill, image, "jpg"
