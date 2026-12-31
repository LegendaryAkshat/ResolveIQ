"""Package the public decision stages, without the server, private data or native extensions."""

import inspect
import re
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from . import (
    catalog,
    evidence,
    investigation,
    invoice,
    invoice_items,
    invoice_ocr,
    operations,
    photos,
    product_index,
    surfaces,
    vision,
)

ROOT = Path(__file__).resolve().parents[1]


def source(module, names: str) -> str:
    """Copy an explicit set of pure functions and constants from a workspace module."""
    parts = []
    for name in names.split():
        value = getattr(module, name)
        if inspect.isfunction(value) or inspect.isclass(value):
            parts.append(inspect.getsource(value))
        elif isinstance(value, re.Pattern):
            parts.append(f"{name} = re.compile({value.pattern!r}, {value.flags})")
        else:
            parts.append(f"{name} = {value!r}")
    return "\n\n".join(parts)


def export_rules(directory: Path) -> None:
    # Only trusted repository files enter this archive. Uploaded text is always JSON data.
    stages = [
        "from __future__ import annotations",
        "import re, math",
        "from datetime import date, datetime, timedelta",
        "from types import SimpleNamespace",
        "import invoice_items",
        "from records import (Check, Claim, EvidenceReport, EvidenceStep, Finding, Invoice, "
        "InvoiceItem, Option, Photo, suggest_part)",
        inspect.getsource(catalog),
        source(operations, "SAFETY TERMINAL customer_due triage"),
        "from merchants import catalog",
        source(invoice, "_invoice_date _ocr_header parse_invoice extract_items"),
        source(
            evidence,
            "PRODUCT_WORDS DEFECTS identity_conflicts photo_conflicts assess merchant_report",
        ),
        source(photos, "combine"),
        source(surfaces, "review"),
        source(
            vision,
            """
            EVIDENCE CATEGORIES COMPONENT_VIEWS rank_prompts vacant_slot review_tie classify_scores
            compare_scores confirm_damage
        """,
        ),
        source(
            investigation,
            """
            DAMAGE_WORDS MISSING_WORDS WITHDRAWN_OR_RESOLVED HISTORICAL_DAMAGE POLICY_BYPASS
            RECOVERY_NOUNS RECOVERY_ADJS RECOVERY_ADVERBS MISSING_DISPUTED REVIEW_WORDS
            NEGATED_ISSUE PART_CONFLICTS NUMBER_WORDS OTHER_PARTS_CLAUSE SPATIAL_LANDMARK
            RECEIVED_PREDICATE MISSING_OR_DAMAGED_PREDICATE _single_item_shortage
            is_withdrawn_or_resolved is_missing_recovered_or_disputed is_historical_damage
            has_policy_bypass needs_quantity_review is_negated has_part_conflict
            reported_missing identify validate_invoice check_coverage check_stock photo_check
            photo_follow_up replacement_options reconcile plan review_merchant_product
        """,
        ),
        f"invoice_ocr = SimpleNamespace(MAX_LINES={invoice_ocr.MAX_LINES})",
    ]
    # The native index constructor reads a private folder. Package only the
    # matching methods, then supply the public fixture in merchants.py.
    matcher = [
        "from __future__ import annotations",
        "import re",
        "from records import ProductMatch",
        source(
            product_index,
            "DASHES CONFUSABLE TOKEN SUFFIX SPLIT_CODE REFERENCE compact unique_keys",
        ),
        "class ProductIndex:",
        source(product_index.ProductIndex, "lookup line_matches match"),
    ]
    items = [
        "from __future__ import annotations",
        "import json, re",
        "from pathlib import Path",
        "from dataclasses import dataclass, replace",
        "MODEL = Path('invoice-items.json')",
        source(
            invoice_items,
            """
            FORMAT CLASSES FEATURES Span Page normalized adjacent features load_model score
            classify INLINE_MODEL INLINE_DESCRIPTION _table_columns pair_items predict
        """,
        ),
    ]
    with ZipFile(directory / "public/rules.zip", "w", compression=ZIP_DEFLATED) as archive:
        archive.writestr("matches.py", "\n\n".join(matcher))
        archive.write(ROOT / "web/demo/merchants.py", "merchants.py")
        archive.write(ROOT / "web/demo/records.py", "records.py")
        archive.write(ROOT / "web/demo/engine.py", "policy.py")
        archive.writestr("workspace.py", "\n\n".join(stages))
        archive.writestr("invoice_items.py", "\n\n".join(items))
        archive.write(invoice_items.MODEL, "invoice-items.json")
        archive.write(ROOT / "tests/fixtures/catalog/products.json", "merchants.json")
