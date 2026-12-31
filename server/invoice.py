"""Read fields conservatively. An ambiguous receipt is a reason to ask for help."""

import logging
import re
from datetime import date, datetime
from io import BytesIO

from PIL import Image, ImageOps, UnidentifiedImageError

from . import invoice_items, invoice_ocr
from .models import Invoice, InvoiceField, InvoiceItem
from .product_index import catalog

MAX_FILE_BYTES = 4 * 1024 * 1024


def clean_image(raw: bytes) -> bytes:
    try:
        with Image.open(BytesIO(raw), formats=["JPEG", "PNG", "WEBP"]) as image:
            max_pixels = 32_000_000 if image.format == "JPEG" else 16_000_000
            if image.width * image.height > max_pixels or min(image.size) < 64:
                limit = max_pixels // 1_000_000
                raise ValueError(f"Use an image between 64 pixels per side and {limit} megapixels.")
            # Let libjpeg decode directly at a reduced DCT scale to bound RAM on
            # high-resolution phone photographs within the 512 MiB container limit.
            if image.format == "JPEG":
                image.draft("RGB", (2000, 2000))
            image.thumbnail((2000, 2000))
            output = BytesIO()
            ImageOps.exif_transpose(image).convert("RGB").save(output, "JPEG", quality=93)
            return output.getvalue()
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
        raise ValueError("Use a readable JPEG, PNG or WebP image.") from exc


def _invoice_date(value: str) -> date | None:
    numeric = re.fullmatch(r"(\d{1,4})([-/])(\d{1,2})\2(\d{1,4})", value)
    if not numeric:
        # A PDF text layer can join adjacent day, month and year fields.
        for pattern in ("%d%b%Y", "%d%B%Y", "%d %b %Y", "%d %B %Y", "%b %d, %Y", "%B %d, %Y"):
            try:
                return datetime.strptime(value, pattern).date()
            except ValueError:
                continue
        return None

    first, _, middle, last = numeric.groups()
    try:
        if len(first) == 4 and len(last) <= 2:
            return date(int(first), int(middle), int(last))
        if len(first) > 2 or len(last) != 4:
            return None
        a, b = int(first), int(middle)
        # Without a locale, either order could be correct for 03/04.
        if a != b and max(a, b) <= 12:
            return None
        return date(int(last), min(a, b), max(a, b))
    except ValueError:
        return None


def parse_invoice(text: str, method: str = "Text") -> Invoice:
    # Allow a value on the next line, but never match a prefix of an unreadable ID.
    lines = text.upper().replace("\r\n", "\n")
    # Receipt headings can appear more than once. Never count one as an ID.
    lines = re.sub(r"(?m)^[ \t]*ORDER[ \t]+(?:SUMMARY|DETAILS|HISTORY|STATUS)[ \t]*$", "", lines)
    # OCR can join the purchase date and order number across two columns.
    # Split only a labeled date followed by an explicit order field.
    lines = re.sub(
        r"(?m)^([ \t]*ORDER[ \t]+(?:PLACED|DATE)\b[^\n]*?\d{4})"
        r"[ \t|~]+(?=ORDER[ \t]*(?:#|ID\b|NUMBER\b|NO\b))",
        r"\1\n",
        lines,
    )

    conflicts: list[InvoiceField] = []

    def values(label: str, value: str) -> set[str]:
        separator = r"(?=[ \t:#\n-])[ \t:#-]*(?:\n[ \t]*)?"
        pattern = rf"^[ \t]*{label}{separator}({value})[ \t]*$"
        return set(re.findall(pattern, lines, flags=re.MULTILINE))

    def unique(field: InvoiceField, label: str, value: str) -> str | None:
        matches = values(label, value)
        if len(matches) > 1:
            conflicts.append(field)
        return matches.pop() if len(matches) == 1 else None

    order = unique(
        "order",
        r"ORDER(?:[ \t]*(?:ID|NO\.?|NUMBER))?",
        r"(?!(?:NUMBER|DATE|PLACED)\b)[A-Z0-9][A-Z0-9-]{2,31}",
    )
    product = unique("product", r"(?:PRODUCT[ \t]*)?SKU", r"[A-Z0-9][A-Z0-9-]{1,31}")
    # Collect every labeled value before parsing. An unreadable second date
    # must not silently leave the first one verified.
    raw_dates = values(r"(?:(?:PURCHASE|INVOICE|ORDER)[ \t]*)?DATE", r"\S[^\n]*?")
    raw_dates.update(values(r"ORDER[ \t]+PLACED", r"\S[^\n]*?"))
    dates = {_invoice_date(value) for value in raw_dates}
    if len(dates) > 1 or (None in dates and len(raw_dates) > 1):
        conflicts.append("purchased")
    purchased = dates.pop() if len(dates) == 1 else None
    numbers = values(r"INVOICE(?:[ \t]*(?:ID|NO\.?|NUMBER))?", r"[A-Z0-9][A-Z0-9/-]{2,47}")
    return Invoice(
        number=next(iter(numbers)) if len(numbers) == 1 else None,
        order=order,
        product=product,
        purchased=purchased,
        method=method,
        conflicts=conflicts,
        catalog_matches=catalog().match(text, ocr="OCR" in method),
    )


def _ocr_header(text: str) -> str:
    # RapidOCR can join every word in a date column. Require a named month
    # and comma, then let the normal date parser validate the calendar date.
    text = re.sub(
        r"(?im)^[ \t]*order[ \t]*placed[ \t:]*([a-z]{3,9})[ \t]*(\d{1,2}),[ \t]*(\d{4})[ \t]*$",
        r"Order placed \1 \2, \3",
        text,
    )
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
