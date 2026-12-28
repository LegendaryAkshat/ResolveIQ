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

SOURCE = Path(__file__).resolve().parents[1] / "tests/fixtures/day8_claims.csv"
REPORT_DATE = date(2026, 12, 28)
LABELS = ("issue", "part", "decision", "first_option")


def examples():
    with SOURCE.open(encoding="utf-8") as f:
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


def evaluate(row):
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
        if mode == "duplicate":
            text += "\nOrder ID: ORD-99999"
        bill, _, _ = read_invoice(text.encode(), "sample.txt")
    stock = service_stock()
    if row["stock"] in {"empty", "unit"}:
        stock = {claim.product: 1} if row["stock"] == "unit" else {}
    else:
        # The fixture specifies which inventory bin to vary, independently of the matcher.
        stock[row["part"]] = int(row["stock"] == "in")
    result = investigate(claim, bill, evidence(row["photo"]), REPORT_DATE, stock, local_only=True)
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
    args = parser.parse_args()
    rows = examples()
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
