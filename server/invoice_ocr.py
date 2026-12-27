"""Convert a scanned page into the same positioned lines as a text invoice."""

import asyncio
import math
import re
import sys
from contextlib import suppress
from functools import cache
from io import BytesIO
from threading import Lock

import numpy as np
from PIL import Image

from .invoice_items import Page, Span, normalized
from .runtime import memory_slot

# PDFium is not thread-safe. Bound concurrent model memory as well.
_render_lock = Lock()
_ocr_lock = Lock()
MAX_SIDE = 2000
MAX_LINES = 1500


def render_page(raw: bytes, index: int) -> Image.Image:
    """Render only the pages needing OCR. Release native buffers before inference."""
    import pypdfium2 as pdfium

    with _render_lock, pdfium.PdfDocument(raw) as pdf:
        page = pdf[index]
        try:
            width, height = page.get_size()
            if not all(math.isfinite(n) and n > 0 for n in (width, height)):
                raise ValueError("Invalid PDF dimensions.")
            bitmap = page.render(scale=MAX_SIDE / max(width, height))
            try:
                return bitmap.to_pil().convert("RGB")
            finally:
                bitmap.close()
        finally:
            page.close()


@cache
def ocr_reader():
    from rapidocr_onnxruntime import RapidOCR

    return RapidOCR(intra_op_num_threads=2, inter_op_num_threads=1)


async def _windows_lines(image: Image.Image):
    from winrt.windows.globalization import Language
    from winrt.windows.graphics.imaging import BitmapPixelFormat, SoftwareBitmap
    from winrt.windows.media.ocr import OcrEngine

    engine = OcrEngine.try_create_from_language(Language("en-US"))
    if engine is None:
        return []
    bitmap = SoftwareBitmap.create_copy_from_buffer(
        image.convert("L").tobytes(), BitmapPixelFormat.GRAY8, image.width, image.height
    )
    try:
        result = await engine.recognize_async(bitmap)
        rows = []
        for line in result.lines:
            words = []
            for word in line.words:
                r = word.bounding_rect
                # OCR can report neighbouring table cells as one line.
                if words and r.x - words[-1][2] > 1.8 * max(r.height, words[-1][3] - words[-1][1]):
                    rows.append(words)
                    words = []
                words.append((r.x, r.y, r.x + r.width, r.y + r.height, word.text))
            if words:
                rows.append(words)
        return rows
    finally:
        bitmap.close()


def _rapid_lines(image: Image.Image):
    lines, _ = ocr_reader()(np.asarray(image)[:, :, ::-1].copy())
    rows = []
    for box, text, confidence in lines or []:
        if confidence < 0.65:
            continue
        x, y = zip(*box, strict=True)
        # RapidOCR sometimes omits the space between a field name and its value.
        text = re.sub(r"^(Model|SKU)(?=[A-Z0-9][A-Z0-9-]{2,})", r"\1 ", text)
        rows.append([(min(x), min(y), max(x), max(y), text)])
    return rows


def _check_code(image: Image.Image, word: tuple) -> str:
    """Re-read likely codes at their original resolution to disambiguate O/0 and I/1."""
    left, top, right, bottom, code = word
    margin = round((bottom - top) * 0.25)
    crop = image.crop((left - margin, top - margin, right + margin, bottom + margin))
    result, _ = ocr_reader()(np.asarray(crop), use_det=False, use_cls=False)
    if result:
        candidate, confidence = result[0]
        similar = str.maketrans("OILSBZ", "011582")
        # Preserve a run of letters when the second read would introduce
        # a lone digit between letters. Both engines can confuse O and zero.
        isolated_digit = any(
            candidate[i].isdigit()
            and candidate[i - 1].isalpha()
            and candidate[i + 1].isalpha()
            and code[i - 1 : i + 2].isalpha()
            for i in range(1, len(candidate) - 1)
        )
        if (
            confidence >= 0.9
            and not isolated_digit
            and candidate.upper().translate(similar) == code.upper().translate(similar)
        ):
            return candidate
    return code


@memory_slot(ocr_reader.cache_clear)
def recognize(image: Image.Image) -> Page:
    """Run offline OCR, keeping normalized geometry for the trained classifier."""
    with _ocr_lock:
        rows = []
        if sys.platform == "win32":
            # Windows language packs are optional. RapidOCR ships its own weights.
            with suppress(ImportError, OSError, RuntimeError, ValueError):
                rows = asyncio.run(_windows_lines(image))
        windows = bool(rows)
        if not rows:
            rows = _rapid_lines(image)
        if len(rows) > MAX_LINES:
            raise ValueError("Too many OCR lines.")
        # Normalize the long side to standard page points. OCR boxes cover only
        # ink, so use a common body size to keep wrapped-line adjacency stable.
        scale = 842 / max(image.size)
        spans = []
        checked = 0
        for row in rows:
            words = [w[4] for w in row]
            if (
                windows
                and checked < 50
                and (len(words) == 1 or words[0].lower().rstrip(":#") in {"model", "sku"})
            ):
                code = words[-1]
                if (
                    re.fullmatch(r"[A-Z0-9./_-]{3,45}", code)
                    and re.search(r"[0-9OI-]", code)
                    and re.search("[A-Z]", code)
                ):
                    words[-1] = _check_code(image, row[-1])
                    checked += 1
            text = normalized(" ".join(words))
            if not text:
                continue
            x, y = row[0][0] * scale, max(word[3] for word in row) * scale
            spans.append(Span(text, x, y, 9, False))
        spans.sort(key=lambda s: (s.y, s.x))
        return Page(
            spans,
            image.width * scale,
            image.height * scale,
            "\n".join(s.text for s in spans),
            ocr=True,
        )


def read_image(image: bytes) -> Page:
    with Image.open(BytesIO(image)) as src:
        return recognize(src.convert("RGB"))
