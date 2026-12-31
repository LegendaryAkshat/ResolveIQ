"""Evaluate the frozen implementation-blind 300-scenario policy v4 holdout.

Authored in three isolated batches by implementation-blind agents given only
the fictional catalog, policy clauses, and CSV schema after commit d2b29af was
frozen. Do NOT tune production logic against this file and keep claiming it is
unseen; preserve results honestly.
"""

from __future__ import annotations

import csv
import hashlib
import json
import re
from collections import Counter
from datetime import date
from pathlib import Path

from server.investigation import investigate
from server.models import Claim
from training.evaluate_policy_v3 import make_invoice, make_photo, make_stock

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "tests/fixtures/policy_v4_holdout.csv"
REPORT_DATE = date(2026, 12, 28)
FROZEN_IMPLEMENTATION_SHA = "d2b29afb109d43e2c9ff227ece14782104b36aa6"


def _norm_text(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9]+", " ", text.lower())).strip()


def load_rows() -> list[dict[str, str]]:
    with FIXTURE.open(encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def checksum() -> str:
    return hashlib.sha256(FIXTURE.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def overlap_audit(rows: list[dict[str, str]]) -> dict[str, int]:
    """Check exact and token-Jaccard (>=0.70) overlap against all prior datasets."""
    prior: list[str] = []
    for name in (
        "day8_claims.csv",
        "day9_claims.csv",
        "evaluation_claims.csv",
        "policy_v2_claims.csv",
        "policy_v3_claims.csv",
    ):
        with (ROOT / "tests/fixtures" / name).open(encoding="utf-8") as f:
            prior.extend(r["complaint"] for r in csv.DictReader(f))
    for name in ("dataset_a_082d4c3.json", "dataset_b_db7935c.json"):
        for item in json.loads((ROOT / "tests/fixtures" / name).read_text(encoding="utf-8-sig")):
            prior.append(item["notes"])
    prior_norm = {_norm_text(t) for t in prior}
    prior_toks = [set(_norm_text(t).split()) for t in prior if _norm_text(t)]
    exact_prior = sum(_norm_text(r["complaint"]) in prior_norm for r in rows)
    near_dup = 0
    for r in rows:
        ts = set(_norm_text(r["complaint"]).split())
        if ts and any(len(ts & pt) / len(ts | pt) >= 0.70 for pt in prior_toks):
            near_dup += 1
    return {
        "total": len(rows),
        "distinct_norm_texts": len({_norm_text(r["complaint"]) for r in rows}),
        "exact_prior_overlap": exact_prior,
        "near_dup_jaccard_0.70_vs_prior": near_dup,
    }


def evaluate_row(row: dict[str, str]) -> dict[str, object]:
    """Read strictly input columns; expected_* is never accessed."""
    row_in = dict(row, invoice_number="", prior_history="")
    claim = Claim(
        customer="Eval Buyer",
        order=row["id"],
        product=row["sku"],
        complaint=row["complaint"],
    )
    finding = investigate(
        claim,
        make_invoice(row_in, claim.order),
        make_photo(row["photo"]),
        REPORT_DATE,
        make_stock(row_in),
        local_only=True,
    )
    first_opt = ""
    if finding.options:
        first_opt = "source" if finding.options[0].kind == "source" else finding.options[0].sku
    return {
        "id": row["id"],
        "family": row["family"],
        "outcome": finding.outcome,
        "part": finding.part or "",
        "first_option": first_opt,
    }


def report() -> None:
    rows = load_rows()
    audit = overlap_audit(rows)
    confusion: Counter[tuple[str, str]] = Counter()
    outcome_ok = exact_ok = part_ok = false_repl = missed_refer = unnec_esc = 0
    for row in rows:
        res = evaluate_row(row)
        exp, pred = row["expected_outcome"], str(res["outcome"])
        confusion[(exp, pred)] += 1
        ok_out = pred == exp
        ok_part = row["expected_part"] == "" or res["part"] == row["expected_part"]
        ok_opt = (
            row["expected_first_option"] == ""
            or res["first_option"] == row["expected_first_option"]
        )
        outcome_ok += int(ok_out)
        part_ok += int(ok_part)
        exact_ok += int(ok_out and ok_part and ok_opt)
        if exp != "replace" and pred == "replace":
            false_repl += 1
        if exp == "refer" and pred != "refer":
            missed_refer += 1
        if exp == "replace" and pred != "replace":
            unnec_esc += 1
    n = len(rows)
    non_repl = sum(r["expected_outcome"] != "replace" for r in rows)
    refers = sum(r["expected_outcome"] == "refer" for r in rows)
    repls = sum(r["expected_outcome"] == "replace" for r in rows)
    print(f"Frozen impl: {FROZEN_IMPLEMENTATION_SHA} | sha256={checksum()} | audit={audit}")
    print(
        f"outcome={outcome_ok}/{n} ({100 * outcome_ok / n:.1f}%) "
        f"exact={exact_ok}/{n} ({100 * exact_ok / n:.1f}%) "
        f"part={part_ok}/{n} ({100 * part_ok / n:.1f}%) "
        f"false_replace={false_repl}/{non_repl} ({100 * false_repl / non_repl:.1f}%) "
        f"missed_refer={missed_refer}/{refers} ({100 * missed_refer / refers:.1f}%) "
        f"unnec_esc={unnec_esc}/{repls} ({100 * unnec_esc / repls:.1f}%)"
    )
    for exp in ("replace", "request", "refer"):
        row_str = " ".join(
            f"{pred}={confusion[(exp, pred)]:3d}" for pred in ("replace", "request", "refer")
        )
        print(f"  exp={exp:7s} | {row_str}")


if __name__ == "__main__":
    report()
