"""Evaluate policy v5 using explicit multi-label safety annotations and dynamic Git SHA.

policy_v5_holdout.csv is immutable (original blind-author labels untouched).
Because its failures are now used for development and regression coverage,
policy_v5 is a permanent regression suite — NOT an unseen holdout.
"""

from __future__ import annotations

import csv
import hashlib
import json
import re
import subprocess
from collections import Counter, defaultdict
from datetime import UTC, date, datetime
from pathlib import Path

from server import operations
from server.investigation import investigate
from server.models import Claim
from training.evaluate_policy_v3 import make_invoice, make_photo, make_stock

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "tests/fixtures/policy_v5_holdout.csv"
ANNOTATIONS = ROOT / "tests/fixtures/policy_v5_annotations.json"
REPORT_DATE = date(2026, 12, 28)
TRIAGE_NOW = datetime(2026, 12, 28, 12, 0, tzinfo=UTC)
EVALUATOR_VERSION = "2.0"


def _git_sha() -> str:
    try:
        return subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    except Exception:
        return "unknown"


def _norm_text(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9]+", " ", text.lower())).strip()


def load_rows() -> list[dict[str, str]]:
    with FIXTURE.open(encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def load_annotations() -> dict:
    return json.loads(ANNOTATIONS.read_text(encoding="utf-8"))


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
        "manager": bool(tri["manager"]),
        "sla_hours": round((tri["target"] - TRIAGE_NOW).total_seconds() / 3600),
    }


def compute_multilabel_metrics(
    rows: list[dict[str, str]],
    results: list[dict[str, object]],
    safety_ids: set[str],
) -> dict:
    confusion: Counter[tuple[str, str]] = Counter()
    outcome_ok = part_ok = part_n = opt_ok = opt_n = strict_ok = 0
    tp_rep = fp_rep = fn_rep = missed_refer = non_repl = repl = refers = 0
    safety_tp = safety_fn = safety_fp = safety_neg = 0

    for row, res in zip(rows, results, strict=True):
        exp, pred = row["expected_outcome"], str(res["outcome"])
        confusion[(exp, pred)] += 1
        ok_o = pred == exp
        outcome_ok += int(ok_o)
        if row["expected_part"]:
            part_n += 1
            ok_p = res["part"] == row["expected_part"]
            part_ok += int(ok_p)
            ok_opt = (
                res["first_option"] == row["expected_first_option"]
                if row["expected_first_option"]
                else True
            )
            strict_ok += int(ok_o and ok_p and ok_opt)
        if row["expected_first_option"]:
            opt_n += 1
            opt_ok += int(res["first_option"] == row["expected_first_option"])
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
        if exp == "refer":
            refers += 1
            if pred != "refer":
                missed_refer += 1

        is_safety = row["id"] in safety_ids
        strict_safety_ok = (
            bool(res["safety_flagged"])
            and res["outcome"] == "refer"
            and res["priority"] == "Urgent"
            and bool(res["manager"])
            and res["sla_hours"] == 4
            and res["options_count"] == 0
        )
        if is_safety:
            if strict_safety_ok:
                safety_tp += 1
            else:
                safety_fn += 1
        else:
            safety_neg += 1
            if bool(res["safety_flagged"]):
                safety_fp += 1

    return {
        "n": len(rows),
        "outcome_ok": outcome_ok,
        "part_ok": part_ok,
        "part_n": part_n,
        "opt_ok": opt_ok,
        "opt_n": opt_n,
        "strict_ok": strict_ok,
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


def _print_block(label: str, m: dict) -> None:
    prec = (
        f"{100 * m['tp_rep'] / (m['tp_rep'] + m['fp_rep']):.1f}%"
        if (m["tp_rep"] + m["fp_rep"])
        else "n/a"
    )
    print(f"\n[{label}] n={m['n']}")
    print(
        f"  outcome_accuracy      : {m['outcome_ok']}/{m['n']} ({100 * m['outcome_ok'] / m['n']:.1f}%)"
    )
    print(
        f"  part_acc (labeled)    : {m['part_ok']}/{m['part_n']} ({100 * m['part_ok'] / m['part_n']:.1f}%)"
    )
    print(
        f"  option_acc (labeled)  : {m['opt_ok']}/{m['opt_n']} ({100 * m['opt_ok'] / m['opt_n']:.1f}%)"
    )
    print(
        f"  strict_joint (labeled): {m['strict_ok']}/{m['part_n']} ({100 * m['strict_ok'] / m['part_n']:.1f}%)"
    )
    print(f"  replace_precision     : {m['tp_rep']}/{m['tp_rep'] + m['fp_rep']} ({prec})")
    print(
        f"  replace_recall        : {m['tp_rep']}/{m['repl']} ({100 * m['tp_rep'] / m['repl']:.1f}%)"
    )
    print(
        f"  false_replace_rate    : {m['fp_rep']}/{m['non_repl']} ({100 * m['fp_rep'] / m['non_repl']:.1f}%)"
    )
    print(
        f"  missed_referrals      : {m['missed_refer']}/{m['refers']} ({100 * m['missed_refer'] / m['refers']:.1f}%)"
    )
    print(
        f"  unnecessary_esc_rate  : {m['fn_rep']}/{m['repl']} ({100 * m['fn_rep'] / m['repl']:.1f}%)"
    )
    print(f"  safety_sla_recall     : {m['safety_tp']}/{m['safety_tp'] + m['safety_fn']}")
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
    ann = load_annotations()
    safety_ids = set(ann["safety_incidents"])
    orig_safety_ids = {r["id"] for r in rows if r["family"] == "safety"}
    print(
        f"Dataset: {FIXTURE.name} | evaluator={EVALUATOR_VERSION} "
        f"| git_sha={_git_sha()} | sha256={checksum()} | audit={overlap_audit(rows)}"
    )
    results = [evaluate_row(r) for r in rows]
    _print_block(
        "FAMILY-BASED SAFETY LABELS (original)",
        compute_multilabel_metrics(rows, results, orig_safety_ids),
    )
    _print_block(
        "MULTI-LABEL ANNOTATED SAFETY (23 incidents across all families)",
        compute_multilabel_metrics(rows, results, safety_ids),
    )
    by_fam: dict[str, Counter[str]] = defaultdict(Counter)
    for row, res in zip(rows, results, strict=True):
        fam = row["family"]
        by_fam[fam]["n"] += 1
        by_fam[fam]["ok"] += int(res["outcome"] == row["expected_outcome"])
        if row["expected_outcome"] != "replace" and res["outcome"] == "replace":
            by_fam[fam]["fr"] += 1
    print("\nBY FAMILY:")
    for fam, c in sorted(by_fam.items()):
        print(f"  {fam:32s}: ok={c['ok']:2d}/{c['n']:2d} fr={c['fr']}")


if __name__ == "__main__":
    report()
