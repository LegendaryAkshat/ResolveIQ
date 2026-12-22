"""Look up invoice identifiers in the merchant's local photo catalog."""

import os
import re
from collections import Counter
from collections.abc import Iterable
from functools import cache
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, TypeAdapter

from .catalog import CATALOG

DEFAULT_DIR = Path(__file__).resolve().parents[1] / "data" / "catalog"
DASHES = str.maketrans("‐‑‒–—−", "------")
CONFUSABLE = str.maketrans("OILSBZ", "011582")
TOKEN = re.compile(r"(?<![\w/-])[A-Z0-9]+(?:-[A-Z0-9]+)*(?![\w/-])")
SUFFIX = re.compile(r"\s+([A-Z])(?![\w/-])")
SPLIT_CODE = re.compile(
    r"(?:(?:MODEL|SKU|UPC)(?:\s+(?:NUMBER|NO\.?))?[\s:#]+)?"
    r"([A-Z0-9-]+(?:\s+[A-Z0-9-]+){1,3})"
)
REFERENCE = re.compile(
    r"^(?:ORDER|INVOICE|RECEIPT|TRACKING|CUSTOMER|PO)"
    r"(?:[ \t]*(?:ID|NO\.?|NUMBER)(?=[ \t:#]|$)|(?=[ \t:#]))[ \t:#]*"
)


class ProductRecord(BaseModel):
    sku: str = Field(pattern=r"^[A-Z0-9]+(?:-[A-Z0-9]+)*(?: [A-Z])?$")
    name: str = Field(min_length=1)
    upc: str = Field(pattern=r"^[0-9]{12}$")
    images: list[str] = Field(default_factory=list)


class ProductMatch(ProductRecord):
    code: str
    via: Literal["SKU", "UPC", "Formatted SKU", "Check OCR"]


def compact(code: str) -> str:
    return code.replace("-", "").replace(" ", "")


def unique_keys(pairs: Iterable[tuple[str, str]]) -> dict[str, str | None]:
    result: dict[str, str | None] = {}
    for key, sku in pairs:
        result[key] = None if key in result else sku
    return result


class ProductIndex:
    def __init__(self, folder: Path):
        manifest = folder / "products.json"
        rows = (
            TypeAdapter(list[ProductRecord]).validate_json(manifest.read_bytes())
            if manifest.is_file()
            else []
        )
        self.products = {p.sku: p for p in rows}
        if len(self.products) != len(rows) or self.products.keys() & CATALOG.keys():
            raise ValueError("Duplicate SKU in product catalog")
        self.upcs = unique_keys((p.upc, p.sku) for p in rows)
        self.compact = unique_keys((compact(p.sku), p.sku) for p in rows)
        self.ocr = unique_keys((compact(p.sku).translate(CONFUSABLE), p.sku) for p in rows)
        # A file shared by different SKUs cannot establish a specific finish or variant.
        counts = Counter(key for p in rows for key in set(p.images))
        self.photos = {}
        for key, count in counts.items():
            if count == 1 and re.fullmatch("[a-f0-9]{64}", key):
                path = folder / "images" / (key + ".jpg")
                if path.is_file() and not path.is_symlink():
                    self.photos[key] = path
        for product in rows:
            product.images = [k for k in product.images if k in self.photos]

    def lookup(self, code: str, *, ocr: bool = False) -> ProductMatch | None:
        if code in self.products:
            sku, via = code, "SKU"
        elif code.isdigit():
            sku, via = self.upcs.get(code), "UPC"
        else:
            key = compact(code)
            sku, via = self.compact.get(key), "Formatted SKU"
            if ocr and " " in code:
                sku, via = self.upcs.get(key) if key.isdigit() else sku, "Check OCR"
            if not sku and ocr and len(key) >= 7:
                candidate = self.ocr.get(key.translate(CONFUSABLE))
                if candidate:
                    pairs = zip(key, compact(candidate), strict=True)
                    changes = sum(a != b for a, b in pairs)
                    # Two misread glyphs (often "11" as "II") still need at
                    # least six unchanged characters and a single candidate.
                    if changes <= (2 if len(key) >= 8 else 1):
                        sku, via = candidate, "Check OCR"
        if sku:
            return ProductMatch(**self.products[sku].model_dump(), code=code, via=via)
        return None

    def line_matches(self, line: str, ocr: bool) -> Iterable[ProductMatch]:
        # OCR sometimes inserts spaces in one model number. Only join an entire
        # short cell, never an arbitrary run of words inside a description.
        if ocr and len(line) <= 64 and (split := SPLIT_CODE.fullmatch(line)):
            candidate = self.lookup(" ".join(split[1].split()), ocr=True)
            if candidate:
                yield candidate
                return
        for token in TOKEN.finditer(line):
            code = token[0]
            # Some merchants use a separate single-letter finish suffix.
            suffix = SUFFIX.match(line, token.end())
            if suffix and (variant := code + " " + suffix[1]) in self.products:
                code = variant
            if match := self.lookup(code, ocr=ocr):
                yield match

    def match(self, text: str, *, ocr: bool = False) -> list[ProductMatch]:
        if not self.products:
            return []
        lines = text.upper().translate(DASHES)
        # Exclude the reference value even when printed on the next line.
        found = {}
        skip_reference = False
        for line in lines.splitlines():
            line = line.strip()
            if not line:
                continue
            label = REFERENCE.match(line)
            if label or skip_reference:
                rest = line[label.end() :] if label else line
                skip_reference = not rest
                line = re.sub(r"^\S+", "", rest)
            line = re.sub(r"[ \t]{0,3}-[ \t]{0,3}", "-", line)
            for match in self.line_matches(line, ocr):
                if match.sku not in found or found[match.sku].via == "Check OCR":
                    found[match.sku] = match
        return list(found.values())


@cache
def catalog() -> ProductIndex:
    return ProductIndex(Path(os.getenv("RESOLVEIQ_CATALOG", DEFAULT_DIR)))
