"""Independently designed 240-scenario policy evaluation suite (12 families x 20).

Run directly to inspect family-level accuracy and escalation counts, or via pytest.
Expected labels are grounded in the fictional warranty policy (§1.1-§4.4), not
reverse-engineered from implementation internals.
"""

from __future__ import annotations

import csv
from collections import Counter
from datetime import date, timedelta
from pathlib import Path

from server.catalog import service_stock
from server.investigation import investigate
from server.invoice import read_invoice
from server.models import Claim, Invoice, Photo
from server.photos import combine
from server.review import flags_for

FIXTURE = Path(__file__).resolve().parents[1] / "tests/fixtures/evaluation_claims.csv"
REPORT_DATE = date(2026, 12, 28)
FIELDS = (
    "id",
    "family",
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
    "notes",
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
    if kind == "uncertain":
        return Photo(
            result="unclear",
            signal="uncertain",
            comparison="uncertain",
            similarity=0.61,
            detail="Inconclusive photo.",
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
            similarity=0.62,
            detail="Possible empty packet or vacant bolt slot.",
        )
    if kind == "weak":
        return Photo(
            result="damage",
            signal="break",
            comparison="similar",
            score=0.749,
            similarity=0.80,
            detail="Borderline confidence.",
        )
    if kind == "boundary":
        return Photo(
            result="damage",
            signal="break",
            comparison="similar",
            score=0.75,
            similarity=0.72,
            detail="Exact boundary score and similarity.",
        )
    if kind == "multiview_conflict":
        return combine(
            [
                Photo(
                    result="damage", signal="break", comparison="similar", score=0.90, detail="a"
                ),
                Photo(result="damage", signal="dent", comparison="similar", score=0.90, detail="b"),
            ]
        )
    if kind == "multiview_agree":
        return combine(
            [
                Photo(
                    result="damage", signal="break", comparison="similar", score=0.91, detail="a"
                ),
                Photo(
                    result="damage", signal="break", comparison="similar", score=0.82, detail="b"
                ),
            ]
        )
    if kind == "multiview_weak":
        return combine(
            [
                Photo(
                    result="damage", signal="break", comparison="similar", score=0.91, detail="a"
                ),
                Photo(
                    result="damage", signal="break", comparison="similar", score=0.74, detail="b"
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
    inv_order = "ORD-WRONG1" if mode == "order_mismatch" else order
    sku = (
        ("LYN-02" if row["sku"] == "AAR-01" else "AAR-01") if mode == "sku_mismatch" else row["sku"]
    )
    purchased = REPORT_DATE - timedelta(days=int(row["age_days"]))
    lines = [f"Order ID: {inv_order}"]
    if mode != "missing_sku":
        lines.append(f"SKU: {sku}")
    if mode == "ambiguous_date":
        lines.append("Date: 03/04/2026")
    elif mode == "dmy_date":
        lines.append(f"Date: {purchased.strftime('%d/%m/%Y')}")
    elif mode != "missing_date":
        lines.append(f"Date: {purchased.isoformat()}")
    if mode == "dup_order":
        lines.append("Order ID: ORD-DUP99")
    if mode == "dup_sku":
        other = "SOL-07" if row["sku"] != "SOL-07" else "AAR-01"
        lines.append(f"SKU: {other}")
    if mode == "dup_date":
        lines.append(f"Date: {(purchased - timedelta(days=20)).isoformat()}")
    if mode == "missing_order":
        lines = [line for line in lines if not line.startswith("Order ID:")]
    if row["invoice_number"]:
        lines.append(f"Invoice No: {row['invoice_number']}")
    bill, _, _ = read_invoice("\n".join(lines).encode("utf-8"), "eval.txt")
    return bill


def make_stock(row: dict[str, str]) -> dict[str, int]:
    stock = service_stock()
    mode = row["stock"]
    target_sku = row["stock_sku"]
    if mode == "empty":
        return {}
    if mode == "unit":
        return {row["sku"]: 1}
    if mode == "catalog":
        return stock
    if mode == "in":
        if target_sku:
            stock[target_sku] = max(1, stock.get(target_sku, 0))
        return stock
    if mode == "service":
        if target_sku:
            stock[target_sku] = 0
        return stock
    if mode == "no_sub":
        if target_sku:
            stock[target_sku] = 0
        for sku in list(stock):
            if sku.endswith(("-03", "-04")) or sku == "NOL-SC-02":
                stock[sku] = 0
        return stock
    return stock


def evaluate_row(row: dict[str, str]) -> dict[str, object]:
    """Run investigation using ONLY input columns; never access expected_* labels."""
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
            "photo_ids": ["same_hash"] if row["photo"] != "none" else [],
            "finding": finding.model_dump(),
        }
        prior = case | {
            "id": 1,
            "created": "2026-12-27T00:00:00+00:00",
            "status": "Approved" if history == "approved" else "In review",
            "order": claim.order if history in {"order", "approved"} else "ORD-PRIOR",
            "invoice": (bill.model_dump(mode="json") if history == "invoice" else {}),
            "photo_ids": ["same_hash"] if history == "photo" else [],
        }
        if history == "invoice":
            prior["invoice"]["purchased"] = "2026-12-01"
        extras = [prior]
        if history == "frequency":
            extras.append(
                prior | {"id": 0, "order": "ORD-PRIOR-0", "created": "2026-12-25T00:00:00+00:00"}
            )
        flags = flags_for([case, *extras])[2]

    return {
        "id": row["id"],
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


def summary(rows: list[dict[str, str]] | None = None) -> None:
    rows = rows or load_rows()
    by_family: dict[str, Counter[str]] = {}
    overall = Counter()
    misses = []
    for row in rows:
        res = evaluate_row(row)
        fam = row["family"]
        by_family.setdefault(fam, Counter())
        ok_outcome = res["outcome"] == row["expected_outcome"]
        ok_part = res["part"] == row["expected_part"]
        ok_opt = res["first_option"] == row["expected_first_option"]
        ok = ok_outcome and ok_part and ok_opt
        if row["expected_flag"]:
            prefix_map = {
                "order": "Same order",
                "approved": "Replacement already approved",
                "invoice": "Invoice number",
                "photo": "Identical photo",
                "frequency": "three claims",
            }
            ok = ok and any(prefix_map[row["expected_flag"]] in f for f in res["flags"])
        by_family[fam]["ok" if ok else "miss"] += 1
        overall["ok" if ok else "miss"] += 1
        overall["outcome_ok" if ok_outcome else "outcome_miss"] += 1
        if not ok:
            misses.append((row, res))
    print(
        f"TOTAL: {len(rows)} | exact={overall['ok']} miss={overall['miss']} | outcome_ok={overall['outcome_ok']}"
    )
    for fam, c in sorted(by_family.items()):
        print(f"  {fam:24s} ok={c['ok']:2d} miss={c['miss']:2d}")
    if misses:
        print("\nMISSES:")
        for row, res in misses:
            print(
                f"  {row['id']} ({row['family']}): exp=({row['expected_outcome']},{row['expected_part']},{row['expected_first_option']}) "
                f"got=({res['outcome']},{res['part']},{res['first_option']}) | {row['complaint'][:65]}"
            )


if __name__ == "__main__":
    summary()
