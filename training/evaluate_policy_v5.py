"""Evaluate the frozen implementation-blind 500-scenario policy v5 holdout.

Authored in five isolated batches by implementation-blind agents given only
the fictional catalog, policy clauses, and CSV schema after commit b3529fd was
frozen. Do NOT tune production code against this file and continue calling it
unseen; preserve original labels and single-shot results honestly.
"""

from __future__ import annotations

import csv
import hashlib
import json
import re
from collections import Counter, defaultdict
from datetime import UTC, date, datetime
from pathlib import Path

from server import operations
from server.investigation import investigate
from server.models import Claim
from training.evaluate_policy_v3 import make_invoice, make_photo, make_stock
from training.evaluate_policy_v4 import _print_summary, compute_metrics

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "tests/fixtures/policy_v5_holdout.csv"
REPORT_DATE = date(2026, 12, 28)
TRIAGE_NOW = datetime(2026, 12, 28, 12, 0, tzinfo=UTC)
FROZEN_IMPLEMENTATION_SHA = "b3529fdf4ecace9a6ac433e798cf05871998e8b4"


def _norm_text(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9]+", " ", text.lower())).strip()


def load_rows() -> list[dict[str, str]]:
    with FIXTURE.open(encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def checksum() -> str:
    return hashlib.sha256(FIXTURE.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def overlap_audit(rows: list[dict[str, str]]) -> dict[str, int]:
    """Check exact and token-Jaccard (>=0.70) overlap against ALL 8 prior datasets."""
    prior: list[str] = []
    for name in (
        "day8_claims.csv",
        "day9_claims.csv",
        "evaluation_claims.csv",
        "policy_v2_claims.csv",
        "policy_v3_claims.csv",
        "policy_v4_holdout.csv",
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
    case = {
        "id": 1,
        "status": "Escalated" if finding.outcome == "refer" else "In review",
        "created": TRIAGE_NOW.isoformat(),
        "complaint": row["complaint"],
        "finding": finding.model_dump(),
        "events": [],
        "contact": {},
    }
    tri = operations.triage(case, TRIAGE_NOW)
    return {
        "id": row["id"],
        "family": row["family"],
        "outcome": finding.outcome,
        "part": finding.part or "",
        "first_option": first_opt,
        "options_count": len(finding.options),
        "safety_flagged": bool(operations.SAFETY.search(row["complaint"])),
        "priority": tri["priority"],
        "manager": tri["manager"],
        "sla_hours": round((tri["target"] - TRIAGE_NOW).total_seconds() / 3600),
    }


def report() -> None:
    rows = load_rows()
    audit = overlap_audit(rows)
    print(
        f"Dataset: {FIXTURE.name} | frozen_impl={FROZEN_IMPLEMENTATION_SHA} "
        f"| sha256={checksum()} | audit={audit}"
    )
    results = [evaluate_row(r) for r in rows]
    # Note: safety_injury family name in v5 is "safety"; compute safety metrics directly too.
    remapped = [
        dict(r, family="safety_injury" if r["family"] == "safety" else r["family"]) for r in rows
    ]
    _print_summary("BLIND POLICY V5 SINGLE-SHOT (n=500)", compute_metrics(remapped, results))

    by_fam: dict[str, Counter[str]] = defaultdict(Counter)
    false_repl = []
    safety_miss = []
    for row, res in zip(rows, results, strict=True):
        fam = row["family"]
        by_fam[fam]["n"] += 1
        by_fam[fam]["ok"] += int(res["outcome"] == row["expected_outcome"])
        if row["expected_outcome"] != "replace" and res["outcome"] == "replace":
            by_fam[fam]["fr"] += 1
            false_repl.append(
                (row["id"], fam, row["expected_outcome"], res["part"], row["complaint"])
            )
        if fam == "safety" and (
            res["outcome"] != "refer"
            or not res["safety_flagged"]
            or res["priority"] != "Urgent"
            or res["sla_hours"] != 4
        ):
            safety_miss.append(
                (
                    row["id"],
                    res["outcome"],
                    res["safety_flagged"],
                    res["priority"],
                    res["sla_hours"],
                    row["complaint"],
                )
            )
    print("\nBY FAMILY:")
    for fam, c in sorted(by_fam.items()):
        print(f"  {fam:32s}: ok={c['ok']:2d}/{c['n']:2d} fr={c['fr']}")
    print(f"\nSAFETY MISSES ({len(safety_miss)}):")
    for m in safety_miss:
        print(" ", m)
    print(f"\nFALSE REPLACEMENTS ({len(false_repl)}):")
    for fr in false_repl:
        print(" ", fr)


if __name__ == "__main__":
    report()
