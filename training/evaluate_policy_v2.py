"""Evaluate the frozen 600-scenario policy v2 suite (200 dev / 200 val / 200 holdout).

Inputs are strictly isolated from expected_* labels. Expected columns are read
only inside scoring(). Never tune implementation rules against the holdout split.
"""

from __future__ import annotations

import csv
import hashlib
from collections import Counter
from datetime import date, timedelta
from pathlib import Path

from server.catalog import service_stock
from server.investigation import investigate
from server.invoice import read_invoice
from server.models import Claim, Invoice, Photo
from server.photos import combine
from server.review import flags_for

FIXTURE = Path(__file__).resolve().parents[1] / "tests/fixtures/policy_v2_claims.csv"
REPORT_DATE = date(2026, 12, 28)
FIELDS = (
    "id",
    "split",
    "family",
    "pair_group",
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


def make_photo(kind: str) -> Photo:
    if kind == "none":
        return Photo()
    if kind == "unavailable":
        return Photo(result="unavailable", detail="Model unavailable.")
    if kind == "mismatch":
        return Photo(
            result="unclear",
            signal="intact",
            comparison="mismatch",
            detail="The photo appears to show a different product.",
        )
    if kind in {"uncertain", "blurred"}:
        return Photo(
            result="unclear",
            signal="uncertain",
            comparison="uncertain",
            similarity=0.58,
            detail="Blurry or inconclusive photo.",
        )
    if kind == "intact":
        return Photo(
            result="unclear",
            signal="intact",
            comparison="similar",
            score=0.91,
            similarity=0.84,
            detail="No clear defect visible.",
        )
    if kind == "missing_hardware":
        return Photo(
            result="unclear",
            signal="missing_hardware",
            comparison="uncertain",
            score=0.95,
            similarity=0.61,
            detail="Possible empty packet or vacant bolt slot.",
        )
    if kind == "weak":
        return Photo(
            result="damage",
            signal="break",
            comparison="similar",
            score=0.749,
            similarity=0.80,
            detail="Below 0.75 confidence gate.",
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
                    result="damage", signal="break", comparison="similar", score=0.81, detail="b"
                ),
            ]
        )
    return Photo(
        result="damage",
        signal=kind,
        comparison="similar",
        score=0.91,
        similarity=0.82,
        detail=f"Controlled {kind} signal.",
    )


def make_invoice(row: dict[str, str], order: str) -> Invoice:
    mode = row["invoice"]
    if mode == "absent":
        return Invoice()
    inv_order = "ORD-BAD99" if mode == "order_mismatch" else order
    sku = (
        ("LYN-02" if row["sku"] == "AAR-01" else "AAR-01") if mode == "sku_mismatch" else row["sku"]
    )
    purchased = REPORT_DATE - timedelta(days=int(row["age_days"]))
    lines = [] if mode == "missing_order" else [f"Order ID: {inv_order}"]
    if mode != "missing_sku":
        lines.append(f"SKU: {sku}")
    if mode == "ambiguous_date":
        lines.append("Date: 04/05/2026")
    elif mode != "missing_date":
        lines.append(f"Date: {purchased.isoformat()}")
    if mode == "dup_order":
        lines.append("Order ID: ORD-DUP77")
    if mode == "dup_sku":
        lines.append(f"SKU: {'SOL-07' if row['sku'] != 'SOL-07' else 'AAR-01'}")
    if mode == "dup_date":
        lines.append(f"Date: {(purchased - timedelta(days=30)).isoformat()}")
    if row["invoice_number"]:
        lines.append(f"Invoice No: {row['invoice_number']}")
    bill, _, _ = read_invoice("\n".join(lines).encode("utf-8"), "eval_v2.txt")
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
    """Run using ONLY input columns; expected_* fields are never read here."""
    claim = Claim(
        customer="Policy Buyer",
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
            "customer": "Policy Buyer",
            "order": claim.order,
            "invoice": bill.model_dump(mode="json"),
            "photo_ids": ["dup_img"] if row["photo"] != "none" else [],
            "finding": finding.model_dump(),
        }
        prior = case | {
            "id": 1,
            "created": "2026-12-27T00:00:00+00:00",
            "status": "Approved" if history == "approved" else "In review",
            "order": claim.order if history in {"order", "approved"} else "ORD-BASE",
            "invoice": bill.model_dump(mode="json") if history == "invoice" else {},
            "photo_ids": ["dup_img"] if history == "photo" else [],
        }
        if history == "invoice":
            prior["invoice"]["purchased"] = "2026-11-15"
        extras = [prior]
        if history == "frequency":
            extras.append(
                prior | {"id": 0, "order": "ORD-BASE-0", "created": "2026-12-24T00:00:00+00:00"}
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


def report() -> None:
    rows = load_rows()
    print(f"Dataset: {FIXTURE.name} | rows={len(rows)} | sha256={checksum()[:16]}...")
    for split in ("dev", "val", "holdout"):
        sub = [r for r in rows if r["split"] == split]
        stats = Counter()
        misses = []
        false_repl = 0
        unnecessary_esc = 0
        mandatory_missed = 0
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
                ok_flag = any(prefix in f for f in res["flags"])
            ok = ok_out and ok_part and ok_opt and ok_flag
            stats["exact" if ok else "miss"] += 1
            stats["outcome" if ok_out else "outcome_miss"] += 1
            if row["expected_outcome"] != "replace" and res["outcome"] == "replace":
                false_repl += 1
            if row["expected_outcome"] == "replace" and res["outcome"] != "replace":
                unnecessary_esc += 1
            if row["expected_outcome"] == "refer" and res["outcome"] != "refer":
                mandatory_missed += 1
            if not ok:
                misses.append((row, res))
        n = len(sub)
        print(
            f"\n[{split.upper():7s}] n={n} exact={stats['exact']}/{n} ({100 * stats['exact'] / n:.1f}%) "
            f"outcome={stats['outcome']}/{n} ({100 * stats['outcome'] / n:.1f}%) "
            f"false_replace={false_repl} unnec_esc={unnecessary_esc} missed_refer={mandatory_missed}"
        )
        for row, res in misses[:12]:
            print(
                f"  MISS {row['id']} ({row['family']}): "
                f"exp=({row['expected_outcome']},{row['expected_part']},{row['expected_first_option']}) "
                f"got=({res['outcome']},{res['part']},{res['first_option']}) | {row['complaint'][:62]}"
            )
        if len(misses) > 12:
            print(f"  ... and {len(misses) - 12} more misses")


if __name__ == "__main__":
    report()
