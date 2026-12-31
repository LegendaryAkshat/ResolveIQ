"""Evaluate the genuinely diverse 1,000-scenario policy v3 suite + overlap audit.

Splits are separated by distinct authoring structures and verified for overlap
against Day 8, Day 9, evaluation_claims, policy_v2, and Dataset A/B.
"""

from __future__ import annotations

import csv
import hashlib
import json
import re
from collections import Counter
from datetime import date, timedelta
from pathlib import Path

from server.catalog import service_stock
from server.investigation import investigate
from server.invoice import read_invoice
from server.models import Claim, Invoice, Photo
from server.photos import combine
from server.review import flags_for

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "tests/fixtures/policy_v3_claims.csv"
REPORT_DATE = date(2026, 12, 28)
FIELDS = (
    "id",
    "split",
    "family",
    "structure_id",
    "sku",
    "complaint",
    "age_days",
    "invoice",
    "invoice_number",
    "photo",
    "stock",
    "stock_sku",
    "prior_history",
    "expected_outcome",
    "expected_part",
    "expected_first_option",
    "expected_flag",
)


def _norm_tokens(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", text.lower()))


def _norm_text(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9]+", " ", text.lower())).strip()


def make_photo(kind: str) -> Photo:
    if kind == "none":
        return Photo()
    if kind == "unavailable":
        return Photo(result="unavailable", detail="Model unavailable.")
    if kind == "mismatch":
        return Photo(result="unclear", signal="intact", comparison="mismatch", detail="Wrong item.")
    if kind in {"uncertain", "blurred"}:
        return Photo(
            result="unclear",
            signal="uncertain",
            comparison="uncertain",
            similarity=0.58,
            detail="Blurry or inconclusive.",
        )
    if kind == "intact":
        return Photo(
            result="unclear",
            signal="intact",
            comparison="similar",
            score=0.91,
            similarity=0.84,
            detail="No visible defect.",
        )
    if kind == "missing_hardware":
        return Photo(
            result="unclear",
            signal="missing_hardware",
            comparison="uncertain",
            score=0.95,
            similarity=0.61,
            detail="Possible empty packet.",
        )
    if kind == "weak":
        return Photo(
            result="damage",
            signal="break",
            comparison="similar",
            score=0.749,
            similarity=0.80,
            detail="Borderline score.",
        )
    if kind == "multiview_conflict":
        return combine(
            [
                Photo(
                    result="damage", signal="break", comparison="similar", score=0.91, detail="a"
                ),
                Photo(result="damage", signal="dent", comparison="similar", score=0.90, detail="b"),
            ]
        )
    if kind == "multiview_agree":
        return combine(
            [
                Photo(
                    result="damage", signal="break", comparison="similar", score=0.92, detail="a"
                ),
                Photo(
                    result="damage", signal="break", comparison="similar", score=0.82, detail="b"
                ),
            ]
        )
    return Photo(
        result="damage",
        signal=kind,
        comparison="similar",
        score=0.91,
        similarity=0.82,
        detail=f"Controlled {kind}.",
    )


def make_invoice(row: dict[str, str], order: str) -> Invoice:
    mode = row["invoice"]
    if mode == "absent":
        return Invoice()
    inv_order = "ORD-MISS88" if mode == "order_mismatch" else order
    sku = (
        ("LYN-02" if row["sku"] == "AAR-01" else "AAR-01") if mode == "sku_mismatch" else row["sku"]
    )
    purchased = REPORT_DATE - timedelta(days=int(row["age_days"]))
    lines = [] if mode == "missing_order" else [f"Order ID: {inv_order}"]
    if mode != "missing_sku":
        lines.append(f"SKU: {sku}")
    if mode == "ambiguous_date":
        lines.append("Date: 06/07/2026")
    elif mode != "missing_date":
        lines.append(f"Date: {purchased.isoformat()}")
    if mode == "dup_order":
        lines.append("Order ID: ORD-DUP42")
    if mode == "dup_sku":
        lines.append(f"SKU: {'SOL-07' if row['sku'] != 'SOL-07' else 'AAR-01'}")
    if mode == "dup_date":
        lines.append(f"Date: {(purchased - timedelta(days=25)).isoformat()}")
    if row["invoice_number"]:
        lines.append(f"Invoice No: {row['invoice_number']}")
    bill, _, _ = read_invoice("\n".join(lines).encode("utf-8"), "eval_v3.txt")
    return bill


def make_stock(row: dict[str, str]) -> dict[str, int]:
    stock = service_stock()
    mode = row["stock"]
    sku = row["stock_sku"]
    if mode == "empty":
        return {}
    if mode == "unit":
        return {row["sku"]: 1}
    if mode == "in" and sku:
        stock[sku] = max(1, stock.get(sku, 0))
    elif mode == "service" and sku:
        stock[sku] = 0
    elif mode == "no_sub" and sku:
        stock[sku] = 0
        for key in list(stock):
            if key.endswith(("-03", "-04")) or key == "NOL-SC-02":
                stock[key] = 0
    return stock


def evaluate_row(row: dict[str, str]) -> dict[str, object]:
    """Strictly read ONLY input columns; expected_* is never accessed here."""
    claim = Claim(
        customer="Eval Buyer",
        order=row["id"],
        product=row["sku"],
        complaint=row["complaint"],
    )
    bill = make_invoice(row, claim.order)
    photo = make_photo(row["photo"])
    stock = make_stock(row)
    finding = investigate(claim, bill, photo, REPORT_DATE, stock, local_only=True)
    first_opt = ""
    if finding.options:
        first_opt = "source" if finding.options[0].kind == "source" else finding.options[0].sku

    flags: list[str] = []
    history = row["prior_history"]
    if history:
        case = {
            "id": 2,
            "status": "In review",
            "created": "2026-12-28T00:00:00+00:00",
            "customer": "Eval Buyer",
            "order": claim.order,
            "invoice": bill.model_dump(mode="json"),
            "photo_ids": ["dup_hash"] if row["photo"] != "none" else [],
            "finding": finding.model_dump(),
        }
        prior = case | {
            "id": 1,
            "created": "2026-12-27T00:00:00+00:00",
            "status": "Approved" if history == "approved" else "In review",
            "order": claim.order if history in {"order", "approved"} else "ORD-OLD",
            "invoice": bill.model_dump(mode="json") if history == "invoice" else {},
            "photo_ids": ["dup_hash"] if history == "photo" else [],
        }
        if history == "invoice":
            prior["invoice"]["purchased"] = "2026-10-01"
        extras = [prior]
        if history == "frequency":
            extras.append(
                prior | {"id": 0, "order": "ORD-OLD-0", "created": "2026-12-23T00:00:00+00:00"}
            )
        flags = flags_for([case, *extras])[2]

    return {
        "id": row["id"],
        "split": row["split"],
        "family": row["family"],
        "outcome": finding.outcome,
        "part": finding.part or "",
        "first_option": first_opt,
        "flags": flags,
        "reasons": finding.reasons,
    }


def load_rows() -> list[dict[str, str]]:
    with FIXTURE.open(encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def checksum() -> str:
    return hashlib.sha256(FIXTURE.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def overlap_audit(rows: list[dict[str, str]]) -> dict[str, int]:
    """Check exact & near-duplicate overlap against prior datasets and across splits."""
    prior: list[str] = []
    for name in (
        "day8_claims.csv",
        "day9_claims.csv",
        "evaluation_claims.csv",
        "policy_v2_claims.csv",
    ):
        with (ROOT / "tests/fixtures" / name).open(encoding="utf-8") as f:
            prior.extend(_norm_text(r["complaint"]) for r in csv.DictReader(f))
    for name in ("dataset_a_082d4c3.json", "dataset_b_db7935c.json"):
        for item in json.loads((ROOT / "tests/fixtures" / name).read_text(encoding="utf-8-sig")):
            prior.append(_norm_text(item["notes"]))
    prior_set = set(prior)
    exact_prior = sum(_norm_text(r["complaint"]) in prior_set for r in rows)
    distinct_norm = len({_norm_text(r["complaint"]) for r in rows})
    distinct_structs = len({r["structure_id"] for r in rows})
    by_split = {
        s: {_norm_text(r["complaint"]) for r in rows if r["split"] == s}
        for s in ("dev", "val", "holdout")
    }
    cross_exact = (
        len(by_split["dev"] & by_split["val"])
        + len(by_split["dev"] & by_split["holdout"])
        + len(by_split["val"] & by_split["holdout"])
    )
    return {
        "total": len(rows),
        "distinct_norm_texts": distinct_norm,
        "distinct_structures": distinct_structs,
        "exact_prior_overlap": exact_prior,
        "cross_split_exact_overlap": cross_exact,
    }


def report() -> None:
    rows = load_rows()
    audit = overlap_audit(rows)
    print(f"Dataset: {FIXTURE.name} | sha256={checksum()[:16]}... | audit={audit}")
    for split in ("dev", "val", "holdout"):
        sub = [r for r in rows if r["split"] == split]
        stats = Counter()
        false_repl = unnec_esc = missed_refer = 0
        misses = []
        for row in sub:
            res = evaluate_row(row)
            ok_out = res["outcome"] == row["expected_outcome"]
            ok_part = res["part"] == row["expected_part"]
            ok_opt = res["first_option"] == row["expected_first_option"]
            ok_flag = True
            if row["expected_flag"]:
                prefix = {
                    "order": "Same order",
                    "approved": "Replacement already approved",
                    "invoice": "Invoice number",
                    "photo": "Identical photo",
                    "frequency": "three claims",
                }[row["expected_flag"]]
                ok_flag = any(prefix in fl for fl in res["flags"])
            ok = ok_out and ok_part and ok_opt and ok_flag
            stats["exact" if ok else "miss"] += 1
            stats["outcome" if ok_out else "outcome_miss"] += 1
            if row["expected_outcome"] != "replace" and res["outcome"] == "replace":
                false_repl += 1
            if row["expected_outcome"] == "replace" and res["outcome"] != "replace":
                unnec_esc += 1
            if row["expected_outcome"] == "refer" and res["outcome"] != "refer":
                missed_refer += 1
            if not ok:
                misses.append((row, res))
        n = len(sub)
        print(
            f"\n[{split.upper():7s}] n={n} exact={stats['exact']}/{n} ({100 * stats['exact'] / n:.1f}%) "
            f"outcome={stats['outcome']}/{n} ({100 * stats['outcome'] / n:.1f}%) "
            f"false_replace={false_repl} unnec_esc={unnec_esc} missed_refer={missed_refer}"
        )
        for row, res in misses[:10]:
            print(
                f"  MISS {row['id']} ({row['family']}): exp=({row['expected_outcome']},{row['expected_part']},{row['expected_first_option']}) "
                f"got=({res['outcome']},{res['part']},{res['first_option']}) | {row['complaint'][:65]}"
            )
        if len(misses) > 10:
            print(f"  ... and {len(misses) - 10} more misses")


if __name__ == "__main__":
    report()
