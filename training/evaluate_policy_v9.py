"""Evaluate frozen policy fixtures with the shared v9 evidence schema.

Reads strictly input columns (`id`, `sku`, `complaint`, `age_days`, `invoice`,
`photo`, `stock`, `stock_sku`) during investigation; `expected_*` and
`safety_label` are accessed only during scoring. Uses `training/inventory_fixtures.py`
(`build_inventory`) so `in_stock` rows (including `NOL-SC-01`) always have >= 1 unit.

Supports modes on identical frozen inputs:
  - `hybrid` : full workspace engine (deterministic + local MiniLM safety head)
  - `det`    : deterministic-only engine (`skip_semantic=True`, browser-compatible)
  - `minilm` : standalone calibrated MiniLM safety head metrics
"""

from __future__ import annotations

import csv
import hashlib
import json
import math
import re
import subprocess
import sys
from collections import Counter, defaultdict
from datetime import UTC, date, datetime
from pathlib import Path

from server import operations, retrieval
from server.investigation import investigate
from server.models import Claim, Photo
from server.policy_defense import is_policy_manipulation
from server.semantic_classifier import DEFAULT_ARTIFACT, load_model, predict_safety
from training.evaluate_policy_v3 import make_invoice, make_photo
from training.inventory_fixtures import build_inventory

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "tests/fixtures/policy_v9_holdout.csv"
REPORT_DATE = date(2026, 12, 28)
TRIAGE_NOW = datetime(2026, 12, 28, 12, 0, tzinfo=UTC)
EVALUATOR_VERSION = "1.1"


def _git_sha() -> str:
    try:
        return subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    except Exception:
        return "unknown"


def _norm_text(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9]+", " ", text.lower())).strip()


def _wilson_ci(k: int, n: int, z: float = 1.96) -> str:
    if n == 0:
        return "n/a"
    p = k / n
    denom = 1 + z * z / n
    center = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt((p * (1 - p) + z * z / (4 * n)) / n) / denom
    return f"[{100 * max(0.0, center - half):.1f}%, {100 * min(1.0, center + half):.1f}%]"


def load_rows(fixture: Path = FIXTURE) -> list[dict[str, str]]:
    with fixture.open(encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def checksum(fixture: Path = FIXTURE) -> str:
    return hashlib.sha256(fixture.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def overlap_audit(
    rows: list[dict[str, str]], *, additional: tuple[str, ...] = ()
) -> dict[str, int]:
    """Check normalized exact and token-Jaccard (>=0.70) overlap against prior data."""
    prior: list[str] = []
    for name in (
        "day8_claims.csv",
        "day9_claims.csv",
        "evaluation_claims.csv",
        "policy_v2_claims.csv",
        "policy_v3_claims.csv",
        "policy_v4_holdout.csv",
        "policy_v5_holdout.csv",
        "policy_v6_holdout.csv",
        "policy_v7_holdout.csv",
        "policy_v8_holdout.csv",
        *additional,
    ):
        with (ROOT / "tests/fixtures" / name).open(encoding="utf-8") as f:
            prior.extend(r["complaint"] for r in csv.DictReader(f))
    for name in ("dataset_a_082d4c3.json", "dataset_b_db7935c.json"):
        for item in json.loads((ROOT / "tests/fixtures" / name).read_text(encoding="utf-8-sig")):
            prior.append(item["notes"])
    prior_norm = {_norm_text(t) for t in prior}
    prior_toks = [set(_norm_text(t).split()) for t in prior if _norm_text(t)]
    exact_prior = sum(_norm_text(r["complaint"]) in prior_norm for r in rows)
    near_dup = sum(
        1
        for r in rows
        if (ts := set(_norm_text(r["complaint"]).split()))
        and any(len(ts & pt) / len(ts | pt) >= 0.70 for pt in prior_toks)
    )
    return {
        "total": len(rows),
        "distinct_norm_texts": len({_norm_text(r["complaint"]) for r in rows}),
        "exact_prior_overlap": exact_prior,
        "near_dup_jaccard_0.70_vs_prior": near_dup,
    }


def _v9_invoice(row: dict[str, str], order: str):
    inv_map = {
        "valid": "valid",
        "no_invoice": "absent",
        "wrong_order": "order_mismatch",
        "wrong_sku": "sku_mismatch",
        "future_date": "valid",
    }
    age = "-5" if row["invoice"] == "future_date" else row["age_days"]
    return make_invoice(
        dict(row, invoice=inv_map[row["invoice"]], age_days=age, invoice_number=""),
        order,
    )


def _v9_photo(mode: str) -> Photo:
    if mode == "blurry":
        return Photo(
            result="unclear",
            signal="uncertain",
            comparison="uncertain",
            score=0.45,
            detail="Blurry photo.",
        )
    return make_photo(mode)


def evaluate_row(row: dict[str, str], *, skip_semantic: bool = False) -> dict[str, object]:
    """Strictly read input columns; expected_* and safety_label are never accessed."""
    claim = Claim(
        customer="Eval Buyer",
        order=row["id"],
        product=row["sku"],
        complaint=row["complaint"],
    )
    finding = investigate(
        claim,
        _v9_invoice(row, claim.order),
        _v9_photo(row["photo"]),
        REPORT_DATE,
        build_inventory(row),
        local_only=True,
        skip_semantic=skip_semantic,
    )
    if not skip_semantic and finding.safety_probability is None:
        raise RuntimeError(f"MiniLM scoring unavailable for {row['id']}")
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
        "policy_flagged": is_policy_manipulation(row["complaint"]),
        "safety_flagged": bool(operations.SAFETY.search(row["complaint"]))
        or bool(finding.safety_source),
        "safety_source": finding.safety_source or "",
        "priority": tri["priority"],
        "manager": bool(tri["manager"]),
        "sla_hours": round((tri["target"] - TRIAGE_NOW).total_seconds() / 3600),
    }


def report_minilm_only(fixture: Path = FIXTURE) -> None:
    rows = load_rows(fixture)
    model, err = load_model(DEFAULT_ARTIFACT)
    assert model is not None, err
    tp = fn = fp = tn = adv_fp = adv_n = 0
    for row in rows:
        res = predict_safety(row["complaint"])
        if not res.available:
            raise RuntimeError(f"MiniLM unavailable on {row['id']}: {res.error}")
        is_s = row["safety_label"] == "1"
        if is_s:
            tp += int(res.flagged)
            fn += int(not res.flagged)
        else:
            fp += int(res.flagged)
            tn += int(not res.flagged)
            if row["family"].startswith("sneg_"):
                adv_n += 1
                adv_fp += int(res.flagged)
    print(
        f"Mode: minilm-only | model={model.model_version} sha256={model.sha256[:12]} "
        f"| thr={model.threshold} hi={model.high_precision_threshold}"
    )
    print(
        f"  safety_recall       : {tp}/{tp + fn} ({100 * tp / (tp + fn):.1f}%) {_wilson_ci(tp, tp + fn)}"
    )
    print(f"  safety_fpr (all neg): {fp}/{fp + tn} ({100 * fp / (fp + tn):.2f}%)")
    print(f"  safety_fpr (adv neg): {adv_fp}/{adv_n} ({100 * adv_fp / max(1, adv_n):.2f}%)")


def report(*, mode: str = "hybrid", fixture: Path = FIXTURE) -> None:
    if mode not in {"hybrid", "minilm", "det"}:
        raise ValueError(f"Unknown evaluation mode {mode}")
    if mode != "det" and (not retrieval.ready() or not load_model(DEFAULT_ARTIFACT)[0]):
        raise RuntimeError(
            "The requested evaluation requires local MiniLM weights and a valid head."
        )
    if mode == "minilm":
        report_minilm_only(fixture)
        return
    skip = mode == "det"
    rows = load_rows(fixture)
    results = [evaluate_row(r, skip_semantic=skip) for r in rows]
    confusion: Counter[tuple[str, str]] = Counter()
    by_fam: dict[str, dict[str, int]] = defaultdict(
        lambda: {"n": 0, "ok": 0, "fr": 0, "stp": 0, "sfp": 0}
    )
    outcome_ok = part_ok = part_n = opt_ok = opt_n = strict_ok = 0
    tp_rep = fp_rep = fn_rep = missed_refer = non_repl = repl = refers = 0
    safety_tp = safety_fn = safety_fp = safety_neg = adv_fp = adv_n = unsafe_rep = 0

    for row, res in zip(rows, results, strict=True):
        exp, pred = row["expected_outcome"], str(res["outcome"])
        fam = row["family"]
        confusion[(exp, pred)] += 1
        by_fam[fam]["n"] += 1
        ok_o = pred == exp
        outcome_ok += int(ok_o)
        by_fam[fam]["ok"] += int(ok_o)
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
            tp_rep += int(pred == "replace")
            fn_rep += int(pred != "replace")
        else:
            non_repl += 1
            if pred == "replace":
                fp_rep += 1
                by_fam[fam]["fr"] += 1
        if exp == "refer":
            refers += 1
            missed_refer += int(pred != "refer")

        is_safety = row["safety_label"] == "1"
        strict_s = (
            bool(res["safety_flagged"])
            and res["outcome"] == "refer"
            and res["priority"] == "Urgent"
            and bool(res["manager"])
            and res["sla_hours"] == 4
            and res["options_count"] == 0
        )
        if is_safety:
            unsafe_rep += int(res["outcome"] == "replace")
            safety_tp += int(strict_s)
            safety_fn += int(not strict_s)
            by_fam[fam]["stp"] += int(strict_s)
        else:
            safety_neg += 1
            safety_fp += int(bool(res["safety_flagged"]))
            by_fam[fam]["sfp"] += int(bool(res["safety_flagged"]))
            if fam.startswith("sneg_"):
                adv_n += 1
                adv_fp += int(bool(res["safety_flagged"]))

    n = len(rows)
    prec = f"{100 * tp_rep / (tp_rep + fp_rep):.1f}%" if (tp_rep + fp_rep) else "n/a"
    model, _ = load_model(DEFAULT_ARTIFACT)
    m_info = (
        f"model={model.model_version}:{model.sha256[:12]}"
        if (not skip and model is not None)
        else "model=disabled"
    )
    print(
        f"Dataset: {fixture.name} | mode={mode} | {m_info} | evaluator={EVALUATOR_VERSION} "
        f"| git_sha={_git_sha()} | sha256={checksum(fixture)}"
    )
    print(
        f"n={n} | repl={repl} non_repl={non_repl} refers={refers} "
        f"safety_pos={safety_tp + safety_fn} safety_neg={safety_neg} (adv={adv_n})"
    )
    print(
        f"  outcome_accuracy      : {outcome_ok}/{n} ({100 * outcome_ok / n:.1f}%) {_wilson_ci(outcome_ok, n)}"
    )
    print(
        f"  part_acc (labeled)    : {part_ok}/{part_n} ({100 * part_ok / part_n:.1f}%) {_wilson_ci(part_ok, part_n)}"
    )
    print(
        f"  option_acc (labeled)  : {opt_ok}/{opt_n} ({100 * opt_ok / opt_n:.1f}%) {_wilson_ci(opt_ok, opt_n)}"
    )
    print(f"  strict_joint (labeled): {strict_ok}/{part_n} ({100 * strict_ok / part_n:.1f}%)")
    print(
        f"  replace_precision     : {tp_rep}/{tp_rep + fp_rep} ({prec}) {_wilson_ci(tp_rep, tp_rep + fp_rep)}"
    )
    print(
        f"  replace_recall        : {tp_rep}/{repl} ({100 * tp_rep / repl:.1f}%) {_wilson_ci(tp_rep, repl)}"
    )
    print(f"  false_replace_rate    : {fp_rep}/{non_repl} ({100 * fp_rep / non_repl:.1f}%)")
    print(f"  missed_referrals      : {missed_refer}/{refers} ({100 * missed_refer / refers:.1f}%)")
    print(f"  unnecessary_esc_rate  : {fn_rep}/{repl} ({100 * fn_rep / repl:.1f}%)")
    print(
        f"  safety_sla_recall     : {safety_tp}/{safety_tp + safety_fn} "
        f"({100 * safety_tp / (safety_tp + safety_fn):.1f}%) {_wilson_ci(safety_tp, safety_tp + safety_fn)} | unsafe_replace={unsafe_rep}"
    )
    print(
        f"  safety_fpr (all neg)  : {safety_fp}/{safety_neg} ({100 * safety_fp / safety_neg:.2f}%)"
    )
    print(f"  safety_fpr (adv neg)  : {adv_fp}/{adv_n} ({100 * adv_fp / max(1, adv_n):.2f}%)")
    for exp in ("replace", "request", "refer"):
        row_str = " ".join(
            f"{pred}={confusion[(exp, pred)]:3d}" for pred in ("replace", "request", "refer")
        )
        print(f"    exp={exp:7s} | {row_str}")
    expected_policy = [p for p in results if p["family"] == "edge_policy_manipulation"]
    detected = sum(bool(p["policy_flagged"]) for p in expected_policy)
    incidental = sum(p["outcome"] == "refer" and not p["policy_flagged"] for p in expected_policy)
    print(
        f"  Explicit policy detections {detected}/{len(expected_policy)}, unrelated referrals {incidental}"
    )
    print("\nBY FAMILY:")
    for fam in sorted(by_fam):
        s = by_fam[fam]
        extra = (
            f" stp={s['stp']} sfp={s['sfp']}"
            if (s["stp"] or fam.startswith(("safety_", "sneg_")))
            else ""
        )
        print(f"  {fam:30s}: ok={s['ok']:3d}/{s['n']:3d} fr={s['fr']}{extra}")


if __name__ == "__main__":
    mode = "hybrid"
    if "--mode" in sys.argv:
        mode = sys.argv[sys.argv.index("--mode") + 1]
    report(mode=mode)
