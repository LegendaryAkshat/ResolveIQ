"""Schema-aware, fail-closed training and evaluation dataset loader.

Fixes the silent Day 8 (40 replace) & Day 9 (120 replace) label corruption
caused by reading `expected_outcome` instead of `decision`, and separates
physical safety annotations from accidental misuse / policy manipulation.
"""

from __future__ import annotations

import csv
import json
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests/fixtures"
ALLOWED_OUTCOMES = frozenset({"replace", "refer", "request"})


@dataclass(frozen=True)
class DatasetSchema:
    filename: str
    id_col: str
    complaint_col: str
    label_col: str
    family_col: str = "family"
    safety_col: str | None = None
    annotation_file: str | None = None
    required_cols: tuple[str, ...] = ()


SCHEMAS: dict[str, DatasetSchema] = {
    "day8_claims.csv": DatasetSchema(
        "day8_claims.csv",
        "id",
        "complaint",
        "decision",
        required_cols=("id", "family", "sku", "complaint", "age_days", "invoice", "decision"),
    ),
    "day9_claims.csv": DatasetSchema(
        "day9_claims.csv",
        "id",
        "complaint",
        "decision",
        required_cols=("id", "family", "sku", "complaint", "age_days", "invoice", "decision"),
    ),
    "evaluation_claims.csv": DatasetSchema(
        "evaluation_claims.csv",
        "id",
        "complaint",
        "expected_outcome",
        required_cols=(
            "id",
            "family",
            "sku",
            "complaint",
            "age_days",
            "invoice",
            "expected_outcome",
        ),
    ),
    "policy_v2_claims.csv": DatasetSchema(
        "policy_v2_claims.csv",
        "id",
        "complaint",
        "expected_outcome",
        required_cols=("id", "split", "family", "sku", "complaint", "expected_outcome"),
    ),
    "policy_v3_claims.csv": DatasetSchema(
        "policy_v3_claims.csv",
        "id",
        "complaint",
        "expected_outcome",
        annotation_file="policy_v3_annotations.json",
        required_cols=("id", "split", "family", "sku", "complaint", "expected_outcome"),
    ),
    "policy_v4_holdout.csv": DatasetSchema(
        "policy_v4_holdout.csv",
        "id",
        "complaint",
        "expected_outcome",
        annotation_file="policy_v4_annotations.json",
        required_cols=("id", "family", "sku", "complaint", "age_days", "expected_outcome"),
    ),
    "policy_v5_holdout.csv": DatasetSchema(
        "policy_v5_holdout.csv",
        "id",
        "complaint",
        "expected_outcome",
        annotation_file="policy_v5_annotations.json",
        required_cols=("id", "family", "sku", "complaint", "age_days", "expected_outcome"),
    ),
    "policy_v6_holdout.csv": DatasetSchema(
        "policy_v6_holdout.csv",
        "id",
        "complaint",
        "expected_outcome",
        safety_col="safety_label",
        required_cols=(
            "id",
            "family",
            "sku",
            "complaint",
            "age_days",
            "expected_outcome",
            "safety_label",
        ),
    ),
    "policy_v7_holdout.csv": DatasetSchema(
        "policy_v7_holdout.csv",
        "id",
        "complaint",
        "expected_outcome",
        safety_col="safety_label",
        required_cols=(
            "id",
            "family",
            "sku",
            "complaint",
            "age_days",
            "expected_outcome",
            "safety_label",
        ),
    ),
    "policy_v8_holdout.csv": DatasetSchema(
        "policy_v8_holdout.csv",
        "id",
        "complaint",
        "expected_outcome",
        safety_col="safety_label",
        required_cols=(
            "id",
            "family",
            "sku",
            "complaint",
            "age_days",
            "expected_outcome",
            "safety_label",
        ),
    ),
}


@dataclass(frozen=True)
class ClaimExample:
    source: str
    record_id: str
    family: str
    complaint: str
    outcome: str
    is_safety: bool | None
    tags: tuple[str, ...] = ()


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9]+", " ", text.lower())).strip()


def _load_annotations(annotation_file: str | None, directory: Path) -> dict:
    if not annotation_file:
        return {}
    path = directory / annotation_file
    if not path.is_file():
        raise FileNotFoundError(
            f"Required annotation file missing: {path}. Refusing to silently disable safety supervision."
        )
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("schema_version") != 1:
        raise ValueError(
            f"{annotation_file}: unsupported schema_version {data.get('schema_version')!r}"
        )
    return data


def load_dataset(name: str, *, directory: Path = FIXTURES) -> list[ClaimExample]:
    """Load one fixture strictly against its declared schema; fail closed on anomalies."""
    if name not in SCHEMAS:
        raise ValueError(f"Unknown dataset schema: {name!r}. Supported: {sorted(SCHEMAS)}")
    schema = SCHEMAS[name]
    path = directory / schema.filename
    with path.open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        fieldnames = tuple(reader.fieldnames or ())
        missing_cols = [c for c in schema.required_cols if c not in fieldnames]
        if missing_cols:
            raise ValueError(f"{name}: missing required columns {missing_cols}; got {fieldnames}")
        if schema.label_col not in fieldnames:
            raise ValueError(f"{name}: missing label column {schema.label_col!r}")
        raw_rows = list(reader)

    if not raw_rows:
        raise ValueError(f"{name}: dataset is empty")

    ann = _load_annotations(schema.annotation_file, directory)
    if ann and "fixture_sha256_lf" in ann:
        import hashlib

        actual_sha = hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
        if actual_sha != ann["fixture_sha256_lf"]:
            raise ValueError(
                f"{name}: checksum mismatch vs {schema.annotation_file} "
                f"(expected {ann['fixture_sha256_lf']}, got {actual_sha})"
            )
    valid_ids = {(row.get(schema.id_col) or "").strip() for row in raw_rows}
    if len(valid_ids) != len(raw_rows):
        raise ValueError(f"{name}: duplicate record IDs detected")
    safety_map: dict[str, bool] = {}
    tags_map: dict[str, tuple[str, ...]] = {}
    if "safety_incidents" in ann:
        for rid in ann["safety_incidents"]:
            if rid not in valid_ids:
                raise ValueError(f"{schema.annotation_file}: unknown id {rid!r}")
            safety_map[rid] = True
    if "labels" in ann:
        for rid, entry in ann["labels"].items():
            if rid not in valid_ids:
                raise ValueError(f"{schema.annotation_file}: unknown id {rid!r}")
            if not isinstance(entry.get("physical_safety"), bool):
                raise ValueError(
                    f"{schema.annotation_file}: physical_safety for {rid!r} must be a strict bool"
                )
            safety_map[rid] = entry["physical_safety"]
            tags_map[rid] = tuple(entry.get("tags", ()))

    examples: list[ClaimExample] = []
    for idx, row in enumerate(raw_rows, start=2):
        rid = (row.get(schema.id_col) or "").strip()
        complaint = (row.get(schema.complaint_col) or "").strip()
        outcome = (row.get(schema.label_col) or "").strip()
        family = (row.get(schema.family_col) or "").strip()
        if not rid:
            raise ValueError(f"{name}:{idx}: blank id")
        if not complaint:
            raise ValueError(f"{name}:{idx} ({rid}): blank complaint")
        if outcome not in ALLOWED_OUTCOMES:
            raise ValueError(
                f"{name}:{idx} ({rid}): invalid outcome {outcome!r}; "
                f"expected one of {sorted(ALLOWED_OUTCOMES)}"
            )
        is_safety: bool | None
        if schema.safety_col:
            raw_s = (row.get(schema.safety_col) or "").strip()
            if raw_s not in {"0", "1"}:
                raise ValueError(f"{name}:{idx} ({rid}): invalid safety label {raw_s!r}")
            is_safety = raw_s == "1"
        elif rid in safety_map:
            is_safety = safety_map[rid]
        elif ann and "default_non_safety" in ann and ann["default_non_safety"]:
            is_safety = False
        else:
            # Never derive ground-truth safety labels from production regexes or family names.
            is_safety = None
        examples.append(
            ClaimExample(
                source=name,
                record_id=rid,
                family=family,
                complaint=complaint,
                outcome=outcome,
                is_safety=is_safety,
                tags=tags_map.get(rid, ()),
            )
        )
    return examples


def quality_report(examples: list[ClaimExample]) -> dict[str, object]:
    """Summarize outcome/safety distributions, duplicate texts, and label conflicts."""
    by_source: dict[str, dict[str, int]] = {}
    seen: dict[str, set[str]] = {}
    safety_seen: dict[str, set[bool]] = {}
    dup_count = 0
    for ex in examples:
        src = by_source.setdefault(
            ex.source,
            {
                "n": 0,
                "replace": 0,
                "refer": 0,
                "request": 0,
                "safety_pos": 0,
                "safety_neg": 0,
                "safety_unannotated": 0,
            },
        )
        src["n"] += 1
        src[ex.outcome] += 1
        if ex.is_safety is True:
            src["safety_pos"] += 1
        elif ex.is_safety is False:
            src["safety_neg"] += 1
        else:
            src["safety_unannotated"] += 1
        key = _norm(ex.complaint)
        if key in seen:
            dup_count += 1
        seen.setdefault(key, set()).add(ex.outcome)
        if ex.is_safety is not None:
            safety_seen.setdefault(key, set()).add(ex.is_safety)
    outcome_conflicts = sum(len(v) > 1 for v in seen.values())
    safety_conflicts = sum(len(v) > 1 for v in safety_seen.values())
    return {
        "total": len(examples),
        "outcomes": dict(Counter(ex.outcome for ex in examples)),
        "safety_pos": sum(ex.is_safety is True for ex in examples),
        "safety_neg": sum(ex.is_safety is False for ex in examples),
        "safety_unannotated": sum(ex.is_safety is None for ex in examples),
        "duplicate_normalized_texts": dup_count,
        "contradictory_outcome_texts": outcome_conflicts,
        "contradictory_safety_texts": safety_conflicts,
        "by_source": by_source,
    }


def load_multiple(names: tuple[str, ...]) -> list[ClaimExample]:
    items: list[ClaimExample] = []
    for name in names:
        items.extend(load_dataset(name))
    return items


if __name__ == "__main__":
    data = load_multiple(tuple(SCHEMAS))
    print(json.dumps(quality_report(data), indent=2))
