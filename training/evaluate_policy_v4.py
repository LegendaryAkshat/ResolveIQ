"""Evaluate policy v4 with uninflated metrics and separate disputed OOS adjudication.

policy_v4_holdout.csv is frozen verbatim (original blind-author labels untouched).
Because its failures have now been used to build regression coverage, policy_v4
is a permanent regression suite — NOT an unseen holdout. Use policy_v5 for
unseen generalization measurement.
"""

from __future__ import annotations

import csv
import hashlib
import json
import re
from collections import Counter
from datetime import UTC, date, datetime
from pathlib import Path

from server import catalog, operations
from server.investigation import investigate
from server.models import Claim
from training.evaluate_policy_v3 import make_invoice, make_photo, make_stock

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "tests/fixtures/policy_v4_holdout.csv"
REPORT_DATE = date(2026, 12, 28)
TRIAGE_NOW = datetime(2026, 12, 28, 12, 0, tzinfo=UTC)
FROZEN_IMPLEMENTATION_SHA = "d2b29afb109d43e2c9ff227ece14782104b36aa6"

# Six Batch 2 rows where the blind author wrote expected_outcome=replace on
# out-of-stock NOL-SC-01 (initial_stock=0, certified substitute NOL-SC-02).
# Under Policy §4.2, manager approval requires outcome="refer" with NOL-SC-02.
DISPUTED_OOS_IDS = frozenset({"H4-117", "H4-129", "H4-149", "H4-163", "H4-186", "H4-199"})
SAFETY_IDS = frozenset({"H4-273", "H4-274", "H4-275", "H4-276", "H4-277"})


def _norm_text(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9]+", " ", text.lower())).strip()


def load_rows() -> list[dict[str, str]]:
    with FIXTURE.open(encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def checksum() -> str:
    return hashlib.sha256(FIXTURE.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def adjudicate_row(row: dict[str, str]) -> dict[str, str]:
    """Return policy-adjudicated labels for disputed OOS NOL-SC-01 rows only."""
    if row["id"] in DISPUTED_OOS_IDS:
        assert row["expected_part"] == "NOL-SC-01"
        assert catalog.service_stock()["NOL-SC-01"] == 0
        assert catalog.service_stock()["NOL-SC-02"] > 0
        return dict(row, expected_outcome="refer", expected_first_option="NOL-SC-02")
    return row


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


def compute_metrics(rows: list[dict[str, str]], results: list[dict[str, object]]) -> dict:
    """Compute strictly uninflated metrics — blank expected_part is excluded, not counted right."""
    confusion: Counter[tuple[str, str]] = Counter()
    outcome_ok = 0
    part_labeled = part_ok = 0
    opt_labeled = opt_ok = 0
    strict_labeled = strict_ok = 0
    tp_rep = fp_rep = fn_rep = 0
    missed_refer = 0
    non_repl = repl = refers = 0
    safety_tp = safety_fn = safety_fp = safety_neg = 0

    for row, res in zip(rows, results, strict=True):
        exp, pred = row["expected_outcome"], str(res["outcome"])
        confusion[(exp, pred)] += 1
        ok_out = pred == exp
        outcome_ok += int(ok_out)

        has_part = bool(row["expected_part"])
        has_opt = bool(row["expected_first_option"])
        ok_part = res["part"] == row["expected_part"] if has_part else None
        ok_opt = res["first_option"] == row["expected_first_option"] if has_opt else None
        if has_part:
            part_labeled += 1
            part_ok += int(bool(ok_part))
        if has_opt:
            opt_labeled += 1
            opt_ok += int(bool(ok_opt))
        if has_part:
            strict_labeled += 1
            strict_ok += int(ok_out and bool(ok_part) and (True if not has_opt else bool(ok_opt)))

        if exp == "replace":
            repl += 1
            if pred == "replace":
                tp_rep += 1
            else:
                fn_rep += 1
        else:
            non_repl += 1
            if pred == "replace":
                fp_rep += 1
        if exp == "refer" and pred != "refer":
            missed_refer += 1
        if exp == "refer":
            refers += 1

        is_safety = row["family"] == "safety_injury"
        flagged = bool(res["safety_flagged"])
        if is_safety:
            if flagged:
                safety_tp += 1
            else:
                safety_fn += 1
        else:
            safety_neg += 1
            if flagged:
                safety_fp += 1

    return {
        "n": len(rows),
        "outcome_ok": outcome_ok,
        "part_ok": part_ok,
        "part_labeled": part_labeled,
        "opt_ok": opt_ok,
        "opt_labeled": opt_labeled,
        "strict_ok": strict_ok,
        "strict_labeled": strict_labeled,
        "tp_rep": tp_rep,
        "fp_rep": fp_rep,
        "fn_rep": fn_rep,
        "non_repl": non_repl,
        "repl": repl,
        "refers": refers,
        "missed_refer": missed_refer,
        "safety_tp": safety_tp,
        "safety_fn": safety_fn,
        "safety_fp": safety_fp,
        "safety_neg": safety_neg,
        "confusion": confusion,
    }


def _print_summary(label: str, m: dict) -> None:
    prec = (
        f"{100 * m['tp_rep'] / (m['tp_rep'] + m['fp_rep']):.1f}%"
        if (m["tp_rep"] + m["fp_rep"])
        else "n/a"
    )
    rec = f"{100 * m['tp_rep'] / m['repl']:.1f}%" if m["repl"] else "n/a"
    print(f"\n[{label}] n={m['n']}")
    print(
        f"  outcome_accuracy      : {m['outcome_ok']}/{m['n']} ({100 * m['outcome_ok'] / m['n']:.1f}%)"
    )
    print(
        f"  part_acc (labeled)    : {m['part_ok']}/{m['part_labeled']} ({100 * m['part_ok'] / m['part_labeled']:.1f}%)"
    )
    print(
        f"  option_acc (labeled)  : {m['opt_ok']}/{m['opt_labeled']} ({100 * m['opt_ok'] / m['opt_labeled']:.1f}%)"
    )
    print(
        f"  strict_joint (labeled): {m['strict_ok']}/{m['strict_labeled']} ({100 * m['strict_ok'] / m['strict_labeled']:.1f}%)"
    )
    print(f"  replace_precision     : {m['tp_rep']}/{m['tp_rep'] + m['fp_rep']} ({prec})")
    print(f"  replace_recall        : {m['tp_rep']}/{m['repl']} ({rec})")
    print(
        f"  false_replace_rate    : {m['fp_rep']}/{m['non_repl']} ({100 * m['fp_rep'] / m['non_repl']:.1f}%)"
    )
    print(
        f"  missed_referrals      : {m['missed_refer']}/{m['refers']} ({100 * m['missed_refer'] / m['refers']:.1f}%)"
    )
    print(
        f"  unnecessary_esc_rate  : {m['fn_rep']}/{m['repl']} ({100 * m['fn_rep'] / m['repl']:.1f}%)"
    )
    print(f"  safety_recall         : {m['safety_tp']}/{m['safety_tp'] + m['safety_fn']}")
    print(
        f"  safety_fpr            : {m['safety_fp']}/{m['safety_neg']} ({100 * m['safety_fp'] / m['safety_neg']:.2f}%)"
    )
    for exp in ("replace", "request", "refer"):
        row_str = " ".join(
            f"{pred}={m['confusion'][(exp, pred)]:3d}" for pred in ("replace", "request", "refer")
        )
        print(f"    exp={exp:7s} | {row_str}")


def report() -> None:
    rows = load_rows()
    audit = overlap_audit(rows)
    results = [evaluate_row(r) for r in rows]
    print(f"Dataset: {FIXTURE.name} | sha256={checksum()} | audit={audit}")
    _print_summary("ORIGINAL BLIND-AUTHOR LABELS", compute_metrics(rows, results))
    adj_rows = [adjudicate_row(r) for r in rows]
    _print_summary(
        "POLICY-ADJUDICATED LABELS (6 OOS NOL-SC-01 -> refer/NOL-SC-02)",
        compute_metrics(adj_rows, results),
    )


if __name__ == "__main__":
    report()
