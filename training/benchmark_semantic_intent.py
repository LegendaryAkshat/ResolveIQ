"""Clean semantic intent & safety benchmark using schema-aware, uncontaminated labels.

Fixes the two bugs in the prior experiment:
  1. Uses `training.dataset_loader` so all 40 Day 8 & 120 Day 9 replacements
     are correctly labeled `replace` (160 previously corrupted rows fixed).
  2. Uses explicit multi-label safety annotations (`policy_v3_annotations.json`,
     `policy_v4_annotations.json`, `policy_v5_annotations.json`) instead of
     circular production regex matches or `safety_bypass` family names
     (94 previously mislabeled non-safety rows cleaned).

Trains strictly on datasets prior to `policy_v6` and evaluates OUT-OF-SAMPLE
on `policy_v6_holdout.csv` (n=600, 100 safety pos, 100 adversarial safety neg).
"""

from __future__ import annotations

import gzip
import hashlib
import json
import math
import re
import time

import numpy as np

from server import retrieval
from server.safety import assess_safety
from training.dataset_loader import ClaimExample, load_multiple, quality_report
from training.evaluate_policy_v6 import evaluate_row, load_rows

BUCKETS = 4096
TRAIN_SOURCES = (
    "day8_claims.csv",
    "day9_claims.csv",
    "evaluation_claims.csv",
    "policy_v2_claims.csv",
    "policy_v3_claims.csv",
    "policy_v4_holdout.csv",
    "policy_v5_holdout.csv",
)


def _hash(feature: str) -> tuple[int, float]:
    val = int.from_bytes(hashlib.blake2b(feature.encode("utf-8"), digest_size=8).digest(), "little")
    return val % BUCKETS, (1.0 if (val >> 32) & 1 else -1.0)


def featurize(text: str) -> dict[int, float]:
    cleaned = re.sub(r"\s+", " ", re.sub(r"[^a-z0-9' ]+", " ", text.lower())).strip()
    words = cleaned.split()
    counts: dict[int, float] = {}
    for i, w in enumerate(words):
        b, s = _hash(f"w:{w}")
        counts[b] = counts.get(b, 0.0) + s
        if i + 1 < len(words):
            b2, s2 = _hash(f"b:{w}_{words[i + 1]}")
            counts[b2] = counts.get(b2, 0.0) + s2
    padded = f" {cleaned} "
    for n in (3, 4, 5):
        for i in range(max(0, len(padded) - n + 1)):
            b, s = _hash(f"c{n}:{padded[i : i + n]}")
            counts[b] = counts.get(b, 0.0) + s * 0.5
    norm = math.sqrt(sum(v * v for v in counts.values())) or 1.0
    return {k: v / norm for k, v in counts.items()}


def _sigmoid(z: float) -> float:
    if z >= 0:
        return 1.0 / (1.0 + math.exp(-z))
    ez = math.exp(z)
    return ez / (1.0 + ez)


def fit_hashed_lr(
    examples: list[ClaimExample],
    target: str,
    *,
    epochs: int = 12,
    lr: float = 0.6,
    l2: float = 1e-4,
) -> tuple[list[float], float]:
    rows = [
        (
            featurize(ex.complaint),
            1 if (ex.is_safety if target == "safety" else ex.outcome != "replace") else 0,
        )
        for ex in examples
        if (target != "safety" or ex.is_safety is not None)
    ]
    pos = sum(y for _, y in rows)
    neg = len(rows) - pos
    pw = neg / max(1, pos)
    w = [0.0] * BUCKETS
    b = 0.0
    for _ in range(epochs):
        for x, y in rows:
            p = _sigmoid(b + sum(w[k] * v for k, v in x.items()))
            err = (p - y) * (pw if y == 1 else 1.0)
            for k, v in x.items():
                w[k] -= lr * (err * v + l2 * w[k])
            b -= lr * err
    return w, b


def _prf(tp: int, fp: int, fn: int) -> str:
    prec = tp / (tp + fp) if (tp + fp) else 0.0
    rec = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = 2 * prec * rec / (prec + rec) if (prec + rec) else 0.0
    return f"P={prec:.3f} R={rec:.3f} F1={f1:.3f}"


def _eval_binary(y_true: list[int], probs: list[float], thr: float) -> tuple[int, int, int, int]:
    tp = fp = fn = tn = 0
    for y, p in zip(y_true, probs, strict=True):
        pred = int(p >= thr)
        tp += int(y == 1 and pred == 1)
        fp += int(y == 0 and pred == 1)
        fn += int(y == 1 and pred == 0)
        tn += int(y == 0 and pred == 0)
    return tp, fp, fn, tn


def _brier(y_true: list[int], probs: list[float]) -> float:
    return sum((p - y) ** 2 for y, p in zip(y_true, probs, strict=True)) / max(1, len(y_true))


def run() -> None:
    train_all = load_multiple(TRAIN_SOURCES)
    q = quality_report(train_all)
    print(
        f"CLEAN training corpus (prior to v6): total={q['total']} outcomes={q['outcomes']} "
        f"safety_pos={q['safety_pos']} safety_neg={q['safety_neg']} unannotated={q['safety_unannotated']}"
    )

    v6_rows = load_rows()
    v6_texts = [r["complaint"] for r in v6_rows]
    y_nonrep = [0 if r["expected_outcome"] == "replace" else 1 for r in v6_rows]
    y_safety = [1 if r["safety_label"] == "1" else 0 for r in v6_rows]
    adv_mask = [r["family"].startswith("safety_neg_") for r in v6_rows]
    det_res = [evaluate_row(r) for r in v6_rows]

    # Deterministic baseline on policy_v6
    det_sf = [1 if assess_safety(t).flagged else 0 for t in v6_texts]
    det_nr = [0 if d["outcome"] == "replace" else 1 for d in det_res]
    print("\n[1. Deterministic modular engine on policy_v6 (n=600)]")
    tp, fp, fn, _ = _eval_binary(y_safety, [float(x) for x in det_sf], 0.5)
    adv_fp = sum(1 for m, p in zip(adv_mask, det_sf, strict=True) if m and p)
    print(f"  safety      : TP={tp}/100 FP={fp}/500 (adv_fp={adv_fp}/100) {_prf(tp, fp, fn)}")
    tp, fp, fn, _ = _eval_binary(y_nonrep, [float(x) for x in det_nr], 0.5)
    print(f"  non_replace : TP={tp}/368 FP={fp}/232 FR={fn}/368 {_prf(tp, fp, fn)}")

    # Model 2: Clean Hashed Char+Word N-gram LR
    w_nr, b_nr = fit_hashed_lr(train_all, "non_replace")
    w_sf, b_sf = fit_hashed_lr(train_all, "safety")
    t0 = time.perf_counter()
    p_nr = [_sigmoid(b_nr + sum(w_nr[k] * v for k, v in featurize(t).items())) for t in v6_texts]
    p_sf = [_sigmoid(b_sf + sum(w_sf[k] * v for k, v in featurize(t).items())) for t in v6_texts]
    h_ms = (time.perf_counter() - t0) * 1000 / len(v6_texts)
    raw = json.dumps(
        {
            "nr": [round(x, 3) for x in w_nr],
            "bnr": round(b_nr, 3),
            "sf": [round(x, 3) for x in w_sf],
            "bsf": round(b_sf, 3),
        },
        separators=(",", ":"),
    ).encode("utf-8")
    gz_b = len(gzip.compress(raw, 9))
    print(
        f"\n[2. Clean Hashed Char+Word N-gram LR] json={len(raw):,} B | gzip={gz_b:,} B | {h_ms:.2f} ms/claim"
    )
    tp, fp, fn, _ = _eval_binary(y_safety, p_sf, 0.5)
    adv_fp = sum(1 for m, p in zip(adv_mask, p_sf, strict=True) if m and p >= 0.5)
    print(
        f"  safety @0.50: TP={tp}/100 FP={fp}/500 (adv_fp={adv_fp}/100) Brier={_brier(y_safety, p_sf):.4f} {_prf(tp, fp, fn)}"
    )
    tp, fp, fn, _ = _eval_binary(y_nonrep, p_nr, 0.5)
    print(
        f"  nonrep @0.50: TP={tp}/368 FP={fp}/232 Brier={_brier(y_nonrep, p_nr):.4f} {_prf(tp, fp, fn)}"
    )
    hyb_sf = sum(
        1 for y, d, p in zip(y_safety, det_sf, p_sf, strict=True) if y == 1 and (d or p >= 0.85)
    )
    hyb_fp = sum(
        1 for y, d, p in zip(y_safety, det_sf, p_sf, strict=True) if y == 0 and (d or p >= 0.85)
    )
    print(f"  hybrid safety (det OR p>=0.85): TP={hyb_sf}/100 FP={hyb_fp}/500")

    # Model 3: Existing MiniLM embeddings + calibrated linear head (workspace-only)
    if retrieval.ready():
        train_sf = [ex for ex in train_all if ex.is_safety is not None]
        x_tr_all = np.vstack(
            [
                retrieval.embed([ex.complaint for ex in train_all[i : i + 64]])
                for i in range(0, len(train_all), 64)
            ]
        )
        x_tr_sf = np.vstack(
            [
                retrieval.embed([ex.complaint for ex in train_sf[i : i + 64]])
                for i in range(0, len(train_sf), 64)
            ]
        )
        t1 = time.perf_counter()
        x_va = np.vstack(
            [retrieval.embed(v6_texts[i : i + 64]) for i in range(0, len(v6_texts), 64)]
        )
        e_ms = (time.perf_counter() - t1) * 1000 / len(v6_texts)

        def fit_dense(x: np.ndarray, ys: list[int]) -> tuple[np.ndarray, float]:
            y = np.asarray(ys, dtype=np.float32)
            pos = float(y.sum())
            sw = np.where(y == 1, (len(y) - pos) / max(1.0, pos), 1.0).astype(np.float32)
            w = np.zeros(x.shape[1], dtype=np.float32)
            b = 0.0
            for _ in range(300):
                p = 1.0 / (1.0 + np.exp(-np.clip(x @ w + b, -30, 30)))
                err = (p - y) * sw
                w -= 0.5 * ((x.T @ err) / len(y) + 1e-3 * w)
                b -= 0.5 * float(err.mean())
            return w, b

        wn, bn = fit_dense(x_tr_all, [0 if ex.outcome == "replace" else 1 for ex in train_all])
        ws, bs = fit_dense(x_tr_sf, [1 if ex.is_safety else 0 for ex in train_sf])
        pm_nr = (1.0 / (1.0 + np.exp(-np.clip(x_va @ wn + bn, -30, 30)))).tolist()
        pm_sf = (1.0 / (1.0 + np.exp(-np.clip(x_va @ ws + bs, -30, 30)))).tolist()
        head_gz = len(
            gzip.compress(
                json.dumps(
                    {"nr": [round(float(v), 4) for v in wn], "sf": [round(float(v), 4) for v in ws]}
                ).encode("utf-8"),
                9,
            )
        )
        print(
            f"\n[3. Clean MiniLM + linear head (workspace-only, 0 new WS bytes)] head_gzip={head_gz:,} B | {e_ms:.2f} ms/claim"
        )
        tp, fp, fn, _ = _eval_binary(y_safety, pm_sf, 0.5)
        adv_fp = sum(1 for m, p in zip(adv_mask, pm_sf, strict=True) if m and p >= 0.5)
        print(
            f"  safety @0.50: TP={tp}/100 FP={fp}/500 (adv_fp={adv_fp}/100) Brier={_brier(y_safety, pm_sf):.4f} {_prf(tp, fp, fn)}"
        )
        tp, fp, fn, _ = _eval_binary(y_nonrep, pm_nr, 0.5)
        print(
            f"  nonrep @0.50: TP={tp}/368 FP={fp}/232 Brier={_brier(y_nonrep, pm_nr):.4f} {_prf(tp, fp, fn)}"
        )
        hyb_sf = sum(
            1
            for y, d, p in zip(y_safety, det_sf, pm_sf, strict=True)
            if y == 1 and (d or p >= 0.85)
        )
        hyb_fp = sum(
            1
            for y, d, p in zip(y_safety, det_sf, pm_sf, strict=True)
            if y == 0 and (d or p >= 0.85)
        )
        print(f"  hybrid safety (det OR p>=0.85): TP={hyb_sf}/100 FP={hyb_fp}/500")
    else:
        print("\n[3. MiniLM skipped — weights unavailable]")


if __name__ == "__main__":
    run()
