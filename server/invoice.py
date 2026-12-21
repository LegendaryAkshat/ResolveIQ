"""Read fields conservatively. An ambiguous receipt is a reason to ask for help."""

import re
from datetime import date
from functools import cache
from io import BytesIO

from PIL import Image, ImageOps, UnidentifiedImageError

from .models import Invoice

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
    # OCR may split a label and its value across two lines.
    def unique(pattern: str) -> str | None:
        matches = set(re.findall(pattern, text.upper(), flags=re.MULTILINE))
        return matches.pop() if len(matches) == 1 else None

    order = unique(r"^\s*ORDER(?:\s*(?:ID|NO\.?|NUMBER))?[\s:#-]+([A-Z0-9-]{3,32})\b")
    product = unique(r"^\s*(?:PRODUCT\s*)?SKU[\s:#-]+([A-Z0-9-]{2,32})\b")
    value = unique(r"^\s*(?:(?:PURCHASE|INVOICE|ORDER)\s*)?DATE[\s:#-]+(\d{4}-\d{2}-\d{2})\b")
    try:
        purchased = date.fromisoformat(value) if value else None
    except ValueError:
        purchased = None
    return Invoice(order=order, product=product, purchased=purchased, method=method)


@cache
def ocr_reader():
    from rapidocr_onnxruntime import RapidOCR

    return RapidOCR(intra_op_num_threads=2, inter_op_num_threads=1)


def read_invoice(raw: bytes, filename: str) -> tuple[Invoice, bytes, str]:
    if raw.startswith(b"%PDF-"):
        from pypdf import PdfReader

        try:
            pdf = PdfReader(BytesIO(raw))
            if pdf.is_encrypted or len(pdf.pages) > 3:
                raise ValueError
            text = "\n".join(page.extract_text() for page in pdf.pages)
        except Exception as exc:
            raise ValueError("Use an unlocked text PDF of up to three pages.") from exc
        return parse_invoice(text, "PDF"), raw, "pdf"
    if filename.lower().endswith(".txt"):
        try:
            return parse_invoice(raw.decode("utf-8-sig")), raw, "txt"
        except UnicodeError as exc:
            raise ValueError("The text invoice must be UTF-8.") from exc

    image = clean_image(raw)
    lines, _ = ocr_reader()(image)
    text = "\n".join(line[1] for line in lines or [] if line[2] >= 0.65)
    return parse_invoice(text, "RapidOCR"), image, "jpg"
