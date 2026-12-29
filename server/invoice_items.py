"""Offline inference on text PDFs. Model output is for review, never claim approval.

Run from the ResolveIQ root with: python -m server.invoice_items FILE.pdf
"""

import argparse
import json
import math
import re
import sys
from dataclasses import dataclass, replace
from io import BytesIO
from pathlib import Path

from pypdf import PdfReader, PdfWriter

MODEL = Path(__file__).resolve().parent / "assets" / "invoice-items.json"
FORMAT = "resolveiq-invoice-items-v1"
CLASSES = ("other", "model", "description")
FEATURES = (
    "characters",
    "words",
    "digit_ratio",
    "upper_ratio",
    "lower_ratio",
    "separators",
    "has_letters",
    "has_digits",
    "has_currency",
    "email_like",
    "single_code",
    "sentence_end",
    "bold",
    "point_size",
    "x_fraction",
    "y_fraction",
    "same_column_above",
    "same_column_below",
    "line_of_prose_above",
    "line_of_prose_below",
)


@dataclass(frozen=True)
class Span:
    text: str
    x: float
    y: float
    size: float
    bold: bool


@dataclass
class Page:
    spans: list[Span]
    width: float
    height: float
    text: str = ""
    ocr: bool = False
    has_scan: bool = False


def normalized(s: str) -> str:
    return " ".join(s.split())


def read_pages(raw: bytes, *, require_text: bool = True) -> list[Page]:
    """Convert text runs to top-left coordinates in PDF points."""
    if not raw.startswith(b"%PDF-") or len(raw) > 4 * 1024 * 1024:
        raise ValueError("Choose a PDF up to 4 MB.")
    try:
        # Reject incomplete uploads before the parser attempts to repair them.
        if b"%%EOF" not in raw:
            raise ValueError("Missing PDF end marker")
        pdf = PdfReader(BytesIO(raw))
        if pdf.is_encrypted or not 1 <= len(pdf.pages) <= 3:
            raise ValueError
        pages = []
        for page in pdf.pages:
            if page.rotation:
                # pypdf transforms the content stream in place. Give it a writable
                # copy and keep the source bytes intact for the OCR renderer.
                page = PdfWriter().add_page(page)
                page.transfer_rotation_to_content()
            pages.append(read_page(page))
    except Exception as exc:
        raise ValueError("Expected a readable, unlocked PDF of one to three pages.") from exc
    if require_text and not any(p.spans for p in pages):
        raise ValueError("No selectable text found. Run OCR on this document first.")
    return pages


def read_page(page) -> Page:
    box = page.cropbox
    spans = []

    def visit(text, cm, tm, font, size):
        if not text.strip():
            return
        a, b, c, d, e, f = cm
        x = tm[4] * a + tm[5] * c + e - float(box.left)
        y = float(box.top) - (tm[4] * b + tm[5] * d + f)
        pt = abs(size) * math.hypot(tm[2] * a + tm[3] * c, tm[2] * b + tm[3] * d)
        if not 0 < pt < 300:
            return
        bold = "bold" in str((font or {}).get("/BaseFont", "")).lower()
        for offset, line in enumerate(text.strip().splitlines()):
            if normalized(line):
                spans.append(Span(normalized(line), x, y + offset * pt * 1.2, pt, bold))

    text = page.extract_text(visitor_text=visit)
    spans.sort(key=lambda s: (s.y, s.x))
    # Some scanners add a selectable page number or stamp over a full-page image.
    has_scan = False
    if len(spans) < 12:
        resources = page.get("/Resources")
        objects = resources.get_object().get("/XObject") if resources else None
        if objects:
            for ref in objects.get_object().values():
                obj = ref.get_object()
                if (
                    obj.get("/Subtype") == "/Image"
                    and min(obj.get("/Width", 0), obj.get("/Height", 0)) >= 400
                ):
                    has_scan = True
                    break
    return Page(spans, float(box.width), float(box.height), text, has_scan=has_scan)


def adjacent(a: Span, b: Span) -> bool:
    """Test line alignment without depending on page size or a specific seller."""
    return (
        abs(a.x - b.x) <= max(2.5, a.size * 0.4)
        and a.size * 0.55 <= b.y - a.y <= a.size * 1.8
        and abs(a.size - b.size) <= 0.5
        and a.bold == b.bold
    )


def features(page: Page) -> list[list[float]]:
    lines = page.spans
    matrix = []
    for i, line in enumerate(lines):
        s = line.text
        n = len(s)
        digits = sum(c.isdigit() for c in s)
        upper = sum(c.isupper() for c in s)
        lower = sum(c.islower() for c in s)
        # Neighbors in the same column needn't be adjacent in PDF drawing order.
        above = [a for a in lines[max(0, i - 14) : i] if adjacent(a, line)]
        below = [a for a in lines[i + 1 : i + 15] if adjacent(line, a)]
        matrix.append(
            [
                n,
                len(s.split()),
                digits / n,
                upper / n,
                lower / n,
                sum(s.count(c) for c in "-_/"),
                bool(upper + lower),
                bool(digits),
                any(c in s for c in "$€£₹%"),
                "@" in s,
                bool(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.\-/]{2,45}", s)),
                s.endswith((".", "!", "?")),
                line.bold,
                line.size,
                line.x / page.width,
                line.y / page.height,
                bool(above),
                bool(below),
                any(len(a.text.split()) >= 4 for a in above),
                any(len(a.text.split()) >= 4 for a in below),
            ]
        )
    return matrix


def load_model(path: Path = MODEL) -> dict:
    # A versioned numeric forest avoids unpickling code or requiring sklearn on the server.
    model = json.loads(path.read_text(encoding="utf-8"))
    if (
        model.get("format") != FORMAT
        or model.get("features") != list(FEATURES)
        or model.get("classes") != list(CLASSES)
        or not model.get("trees")
    ):
        raise ValueError("Incompatible invoice extractor. Retrain with the current script.")
    return model


def score(row, trees):
    """Each node is either three class probabilities or [feature, split, left, right]."""
    total = [0.0, 0.0, 0.0]
    for tree in trees:
        node = tree[0]
        while len(node) == 4:
            feature, cut, left, right = node
            node = tree[left if row[feature] <= cut else right]
        for j, probability in enumerate(node):
            total[j] += probability
    return tuple(v / len(trees) for v in total)


def classify(page: Page, model: dict) -> list[tuple]:
    return [score(row, model["trees"]) for row in features(page)]


# PDF generators may draw a field label and its code in a single text run.
INLINE_MODEL = re.compile(
    r"(?:model(?:\s+(?:no\.?|number))?|sku)(?:\s*[:#]\s*|\s+)"
    r"([a-z0-9][a-z0-9_./-]{2,44})",
    re.IGNORECASE,
)
INLINE_DESCRIPTION = re.compile(r"(?:(?:product|item)\s+)?description\s*[:#]\s*(.+)", re.I)


def _table_columns(spans: list[Span], scores: list[tuple], threshold: float) -> dict[int, str]:
    """Use aligned column headings to recover short names the classifier may miss."""
    columns = {}
    model = description = None
    for i, span in enumerate(spans):
        label = span.text.lower().strip(" :#")
        if label in {"model", "model no.", "model no", "model number", "sku", "item code"}:
            model = span
        elif label in {"description", "item description", "product description"}:
            description = span
        elif (
            model
            and description
            and abs(model.y - description.y) < 10
            and abs(model.x - description.x) > 48
            and span.y > max(model.y, description.y)
        ):
            if abs(span.x - model.x) > 24 or not re.fullmatch(r"[\w./-]{3,45}", span.text):
                continue
            if not any(c.isdigit() or c == "-" for c in span.text):
                continue
            nearby = range(max(0, i - 10), min(len(spans), i + 11))
            for j in sorted(nearby, key=lambda k: abs(span.y - spans[k].y)):
                other = spans[j]
                if (
                    j != i
                    and other.y > max(model.y, description.y)
                    and abs(span.y - other.y) < 8
                    and abs(other.x - description.x) < 24
                    and any(c.isalpha() for c in other.text)
                ):
                    columns[i] = "model"
                    # A table row may contain a short title followed by a
                    # full-width paragraph under the code. Prefer that paragraph.
                    if not any(
                        8 < following.y - span.y <= 5 * span.size
                        and abs(following.x - span.x) < 5
                        and scores[k][2] > max(threshold, 0.75)
                        for k, following in enumerate(spans[i + 1 : i + 16], i + 1)
                    ):
                        columns[j] = "description"
                    break
    return columns


def pair_items(page: Page, scores: list[tuple], threshold: float, page_number: int):
    """Join wrapped lines and pair within a page, abstaining on ambiguous matches."""
    models, paragraphs = [], []
    columns = _table_columns(page.spans, scores, threshold)
    uncertain = False
    for i, (span, probs) in enumerate(zip(page.spans, scores, strict=True)):
        labeled = INLINE_DESCRIPTION.fullmatch(span.text)
        if labeled or columns.get(i) == "description":
            paragraphs.append([replace(span, text=labeled[1]) if labeled else span])
            continue
        if columns.get(i) == "model":
            models.append(span)
            continue
        inline = INLINE_MODEL.fullmatch(span.text)
        if inline and (
            any(ch.isdigit() for ch in inline[1]) or (inline[1].isupper() and "-" in inline[1])
        ):
            models.append(replace(span, text=inline[1]))
            continue
        top = max(probs)
        # A close vote can drop a wrapped line even when all codes have matches.
        # Flag it for review without changing the learned extraction threshold.
        if top - sorted(probs)[-2] < 0.10:
            uncertain = True
        if top < threshold:
            continue
        label = CLASSES[probs.index(top)]
        if label == "model":
            models.append(span)
        elif label == "description":
            for block in reversed(paragraphs):
                if adjacent(block[-1], span):
                    block.append(span)
                    break
            else:
                paragraphs.append([span])

    # A code can sit above its text or in a column alongside the paragraph.
    # Match the nearest available candidate first, without reusing either side.
    edges = []
    for i, code in enumerate(models):
        for j, block in enumerate(paragraphs):
            start, end = block[0], block[-1]
            dy = start.y - code.y
            if -end.size <= end.y - code.y and dy <= 8 * start.size:
                # OCR loses font weights. Prefer a nearby wrapped description
                # over an isolated title when both follow the same model number.
                penalty = 0
                if page.ocr and len(block) == 1 and dy > start.size:
                    penalty = 8 * start.size
                edges.append((abs(dy) + penalty, i, j))
    used_codes, used_blocks = set(), set()
    result = []
    for _, i, j in sorted(edges):
        if i in used_codes or j in used_blocks:
            continue
        used_codes.add(i)
        used_blocks.add(j)
        result.append(
            {
                "model_number": models[i].text,
                "description": " ".join(s.text for s in paragraphs[j]),
                "page": page_number,
                "_index": i,
            }
        )
    result.sort(key=lambda r: r["_index"])
    for row in result:
        del row["_index"]
    return result, uncertain or len(result) != len(models) or len(result) != len(paragraphs)


def predict(pages: list[Page], model: dict) -> dict:
    items = []
    needs_review = False
    for number, page in enumerate(pages, 1):
        found, incomplete = pair_items(page, classify(page, model), model["threshold"], number)
        items.extend(found)
        needs_review |= incomplete or not page.spans
    return {"items": items, "needs_review": needs_review or not items}


def extract_invoice_items(raw: bytes, model_path: Path = MODEL) -> dict:
    """Return item pairs without reading a catalogue, training labels or a customer database."""
    return predict(read_pages(raw), load_model(model_path))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pdf", type=Path)
    parser.add_argument("--model", type=Path, default=MODEL)
    args = parser.parse_args()
    try:
        with args.pdf.open("rb") as f:
            output = extract_invoice_items(f.read(4 * 1024 * 1024 + 1), args.model)
    except (OSError, ValueError) as exc:
        parser.exit(1, f"Extraction failed: {exc}\n")
    json.dump(output, sys.stdout, indent=2)
    print()


if __name__ == "__main__":
    main()
