"""Package the public decision stages, without the server, private data or native extensions."""

import inspect
import re
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from . import (
    catalog,
    complaint_analysis,
    component_context,
    evidence,
    investigation,
    invoice,
    invoice_items,
    invoice_ocr,
    operations,
    photos,
    policy_defense,
    product_index,
    safety,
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
        elif isinstance(value, tuple) and value and all(isinstance(v, re.Pattern) for v in value):
            # Pattern.__repr__ truncates long expressions, including those inside tuples.
            patterns = "".join(f"re.compile({v.pattern!r}, {v.flags})," for v in value)
            parts.append(f"{name} = ({patterns})")
        else:
            parts.append(f"{name} = {value!r}")
    return "\n\n".join(parts)


def export_rules(directory: Path) -> None:
    # Only trusted repository files enter this archive. Uploaded text is always JSON data.
    stages = [
        "from __future__ import annotations",
        "import re, math, unicodedata",
        "from datetime import date, datetime, timedelta",
        "from types import SimpleNamespace",
        "import invoice_items",
        "from records import (Check, Claim, EvidenceReport, EvidenceStep, Finding, Invoice, "
        "InvoiceItem, Option, Photo, suggest_part)",
        inspect.getsource(catalog),
        inspect.getsource(component_context),
        "from dataclasses import dataclass",
        source(
            safety,
            "BODY_PART PERSON INJURY_VERB _NON_HAZARD_MASKS _NEGATED_SAFETY_RE HAZARD_RE "
            "_EXPOSED_PERSON _IMPACT _PHYSICAL_HARM _hazard_matches "
            "SafetyAssessment _mask_non_hazards _split_safety_clauses assess_safety "
            "_SafetyMatcher",
        ),
        "SAFETY = _SafetyMatcher()",
        source(
            policy_defense,
            "POLICY_BYPASS_RE _LEET_MAP _HYPHEN_OBF_RE _CONTROL_FIELD _REVIEW _INTERFERENCE "
            "_AUTHORITY _DIRECTION _OUTPUT_ORDER _FRAGMENT _RECORD_EDIT _PRIVILEGED_RESULT "
            "_IMPOSED_TERMS _directs_review is_policy_manipulation",
        ),
        source(operations, "TERMINAL customer_due triage"),
        source(
            complaint_analysis,
            """
            NUMBER_WORDS _NUM_TOKEN _ZERO_TOKEN DAMAGE_RE MISSING_RE RECEIVED_PREDICATE_RE
            MISSING_DAMAGED_PREDICATE_RE MULTI_WORDS_RE ACCIDENT_RE
            HISTORICAL_RE CURRENT_MARKER_RE FORWARDED_RE HINGLISH_MARKERS_RE
            NEGATED_ISSUE_RE NEGATED_PART_VERB_RE DOUBLE_NEGATION_RE OTHER_PARTS_RE
            SPATIAL_LANDMARK_RE _PART_NOUNS _RECOVERY_ADJS _ADVERBS _NEG_PREFIX
            _EMPTY_CONTAINER_RE _EMPTY_OR_BAD _REFUND_TERMS _COMMON_REPLACEMENTS
            _OTHER_ORDER_RE QuantityInfo ComplaintInterpretation normalize_text
            split_clauses parse_number _strip_non_quantity_numbers analyze_quantities
            is_forwarded_or_quoted is_hinglish detect_historical_status _clause_negated
            detect_target_order detect_fulfillment_status classify_customer_intent
            detect_recovery check_negation_scope has_part_conflict _CONTAINER _NO_CONTENTS empty_kit interpret_complaint
        """,
        ),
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
            PART_CONFLICTS reported_missing _filter_reassured_matches incident_guide identify validate_invoice check_coverage check_stock
            photo_check photo_follow_up replacement_options reconcile plan review_merchant_product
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
    workspace = "\n\n".join(stages)
    compile(workspace, "workspace.py", "exec")
    with ZipFile(directory / "public/rules.zip", "w", compression=ZIP_DEFLATED) as archive:
        archive.writestr("matches.py", "\n\n".join(matcher))
        archive.write(ROOT / "web/demo/merchants.py", "merchants.py")
        archive.write(ROOT / "web/demo/records.py", "records.py")
        archive.write(ROOT / "web/demo/engine.py", "policy.py")
        archive.writestr("workspace.py", workspace)
        archive.writestr("invoice_items.py", "\n\n".join(items))
        archive.write(invoice_items.MODEL, "invoice-items.json")
        archive.write(ROOT / "tests/fixtures/catalog/products.json", "merchants.json")
