"""Evaluate decision routing with fixed upstream photo signals and synthetic invoices."""

import argparse
import csv
from collections import Counter
from datetime import date, timedelta
from pathlib import Path
from statistics import median, quantiles
from time import perf_counter

from server.catalog import service_stock
from server.investigation import investigate
from server.invoice import read_invoice
from server.models import Claim, Invoice, Photo
from server.review import flags_for

SOURCE = Path(__file__).resolve().parents[1] / "tests/fixtures/day8_claims.csv"
REPORT_DATE = date(2026, 12, 28)
LABELS = ("issue", "part", "decision", "first_option")


def examples(day9=False):
    path = SOURCE.with_name("day9_claims.csv") if day9 else SOURCE
    with path.open(encoding="utf-8") as f:
        return list(csv.DictReader(f))


def evidence(signal: str) -> Photo:
    if signal == "none":
        return Photo()
    if signal == "unavailable":
        return Photo(result="unavailable", detail="Model unavailable")
    if signal == "mismatch":
        return Photo(
            result="unclear", signal="intact", comparison="mismatch", detail="Different product"
        )
    return Photo(
        result="damage",
        signal="break" if signal == "weak" else signal,
        comparison="similar",
        score=0.749 if signal == "weak" else 0.91,
        detail="Controlled photo signal",
    )


def check_repeat(row, claim, bill, result):
    """Pair the claim with an earlier record. Check alerts separately from routing."""
    repeat = row["repeat"]
    case = {
        "status": "In review",
        "finding": result.model_dump(),
        "created": "2026-12-28T00:00:00+00:00",
        "order": claim.order,
        "invoice": bill.model_dump(mode="json"),
        "id": 2,
        "photo_ids": ["view"] if row["photo"] != "none" else [],
    }
    prior = case | {
        "id": 1,
        "created": "2026-12-27T00:00:00+00:00",
        "order": claim.order if repeat == "order" else "ORD-BASE",
        "invoice": case["invoice"] if repeat == "invoice" else {},
        "photo_ids": ["view"] if repeat == "photo" else [],
    }
    notes = flags_for([case, prior])[2]
    kinds = {"order": "Same order", "invoice": "Invoice number", "photo": "Identical photo"}
    found = {k for k, prefix in kinds.items() if any(note.startswith(prefix) for note in notes)}
    if found != ({repeat} if repeat else set()):
        raise ValueError(f"{row['id']} unexpected duplicate flags {found}")


def inputs(row):
    claim = Claim(
        customer="Test buyer", order=row["id"], product=row["sku"], complaint=row["complaint"]
    )
    bill = Invoice()
    mode = row["invoice"]
    if mode != "absent":
        order = "ORD-99091" if mode == "order" else claim.order
        sku = (
            ("LYN-02" if claim.product == "AAR-01" else "AAR-01")
            if mode == "sku"
            else claim.product
        )
        purchased = REPORT_DATE - timedelta(days=int(row["age_days"]))
        text = f"Order ID: {order}\nSKU: {sku}\nDate: {purchased}"
        if row.get("repeat") == "invoice":
            text += "\nInvoice No: INV-70001"
        if mode == "duplicate":
            text += "\nOrder ID: ORD-99999"
        bill, _, _ = read_invoice(text.encode(), "sample.txt")
    stock = service_stock()
    if row["stock"] in {"empty", "unit"}:
        stock = {claim.product: 1} if row["stock"] == "unit" else {}
    else:
        # The fixture specifies which inventory bin to vary, independently of the matcher.
        stock[row["part"]] = int(row["stock"] == "in")
    return claim, bill, evidence(row["photo"]), stock


def evaluate(row):
    claim, bill, photo, stock = inputs(row)
    result = investigate(claim, bill, photo, REPORT_DATE, stock, local_only=True)
    if "repeat" in row:
        check_repeat(row, claim, bill, result)
    first = ""
    if result.options:
        choice = result.options[0]
        first = "source" if choice.kind == "source" else choice.sku
    # Check the full fallback chain, including which item each option would reserve.
    expected = []
    if row["first_option"]:
        if row["first_option"] != "source":
            expected.append(("substitute", row["first_option"]))
            # The Lynx kit has a second, more expensive compatible replacement.
            if row["part"] == "LYN-HW-01":
                expected.append(("substitute", "LYN-HW-04"))
        expected.append(("source", row["part"]))
        if row["stock"] != "empty" and row["first_option"] == "source":
            expected.append(("exchange", row["sku"]))
    offered = [(option.kind, option.sku) for option in result.options]
    if offered != expected:
        raise ValueError(f"{row['id']} expected options {expected}, received {offered}")
    return {
        "issue": result.issue,
        "part": result.part or "",
        "decision": result.outcome,
        "first_option": first,
    }


def review_sheet(path: Path, rows: list[dict]):
    # Do not show a reviewer expected or predicted labels.
    columns = [k for k in rows[0] if k not in LABELS and k != "family"]
    with path.open("x", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=columns + list(LABELS) + ["notes", "reviewer"])
        writer.writeheader()
        for row in rows:
            writer.writerow({k: row[k] for k in columns})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--review-sheet", type=Path)
    parser.add_argument("--day9", action="store_true")
    parser.add_argument("--split", choices=["development", "reserved"])
    args = parser.parse_args()
    rows = examples(args.day9)
    if args.split:
        if not args.day9:
            parser.error("--split requires --day9")
        rows = [row for row in rows if row["split"] == args.split]
    if args.review_sheet:
        review_sheet(args.review_sheet, rows)
    metrics = Counter()
    durations = []
    for row in rows:
        start = perf_counter()
        actual = evaluate(row)
        durations.append((perf_counter() - start) * 1000)
        for key in LABELS:
            metrics[key] += row[key] == actual[key]
        if any(actual[k] != row[k] for k in LABELS):
            metrics["misses"] += 1
            print(
                row["id"],
                row["family"],
                {k: (row[k], actual[k]) for k in LABELS if row[k] != actual[k]},
            )
        metrics["expected referrals"] += row["decision"] == "refer"
        metrics["referrals"] += actual["decision"] == "refer"
        metrics["unsafe recommendations"] += (
            actual["decision"] == "replace" and row["decision"] != "replace"
        )
        metrics["exact plans"] += (
            actual["decision"] == row["decision"] and actual["first_option"] == row["first_option"]
        )
    print(len(rows), dict(metrics))
    print(
        f"Median {median(durations):.2f} ms, p95 {quantiles(durations, n=100, method='inclusive')[94]:.2f} ms"
    )
    if metrics["misses"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
