"""Use the workspace SKU matcher on the two fictional merchant products."""

import json
from pathlib import Path

from matches import CONFUSABLE, ProductIndex, compact, unique_keys
from records import Record


class PublicCatalog(ProductIndex):
    def __init__(self):
        rows = json.loads(Path("merchants.json").read_text())
        self.products = {r["sku"]: Record(**r) for r in rows}
        self.upcs = unique_keys((p.upc, p.sku) for p in self.products.values())
        self.compact = unique_keys((compact(k), k) for k in self.products)
        self.ocr = unique_keys((compact(k).translate(CONFUSABLE), k) for k in self.products)


merchants = PublicCatalog()


def catalog():
    return merchants
