"""Schema-aware inventory fixture builder for policy evaluations.

Builds inventory strictly from independent input columns (`sku`, `stock`,
optional `stock_sku`). Never reads `expected_part`, `expected_outcome`,
`expected_first_option`, `safety_label`, or `family`.

Fixes Bug 2: `service_stock()` in `server/catalog.py` intentionally keeps
`NOL-SC-01` at 0 for the live warehouse demo. When an evaluation fixture
declares `stock="in_stock"` (or `"in"`/`"catalog"`), every component of the
claimed product must have >= 1 unit available unless a more specific mode
(`service`, `no_sub`, `unit`, `out_of_stock`, `empty`) says otherwise.
"""

from __future__ import annotations

from collections.abc import Mapping

from server.catalog import CATALOG, SUBSTITUTES, service_stock

VALID_STOCK_MODES = frozenset(
    {"in_stock", "in", "catalog", "out_of_stock", "empty", "service", "no_sub", "unit"}
)


def build_inventory(row: Mapping[str, str]) -> dict[str, int]:
    """Build an isolated inventory snapshot strictly from input fields."""
    sku = str(row["sku"]).strip()
    mode = str(row["stock"]).strip()
    stock_sku = str(row.get("stock_sku") or "").strip()
    if mode not in VALID_STOCK_MODES:
        raise ValueError(f"Unsupported inventory stock mode: {mode!r}")

    if mode == "empty":
        return {}
    if mode == "unit":
        return {sku: 1} if sku else {}

    stock = service_stock()
    if mode in {"in_stock", "in", "catalog"}:
        if sku in CATALOG:
            for part in CATALOG[sku].parts:
                stock[part.sku] = max(1, stock.get(part.sku, 0))
        if stock_sku:
            stock[stock_sku] = max(1, stock.get(stock_sku, 0))
        return stock

    if mode == "out_of_stock":
        if sku in CATALOG:
            for part in CATALOG[sku].parts:
                stock[part.sku] = 0
        if stock_sku:
            stock[stock_sku] = 0
        return stock

    if mode == "service":
        if not stock_sku:
            raise ValueError("stock='service' requires an explicit input 'stock_sku'")
        stock[stock_sku] = 0
        for alt in SUBSTITUTES:
            if alt.original == stock_sku:
                stock[alt.sku] = max(1, stock.get(alt.sku, 0))
        return stock

    if mode == "no_sub":
        if not stock_sku:
            raise ValueError("stock='no_sub' requires an explicit input 'stock_sku'")
        stock[stock_sku] = 0
        for alt in SUBSTITUTES:
            if alt.original == stock_sku:
                stock[alt.sku] = 0
        return stock

    raise ValueError(f"Unhandled inventory stock mode: {mode!r}")
