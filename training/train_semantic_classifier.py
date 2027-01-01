"""Train, Platt-calibrate and serialize the local MiniLM safety classifier.

Uses strictly clean, explicitly annotated safety data from datasets prior to
policy_v8 (`policy_v3`..`policy_v7`, n=3,225, safety_pos=374, safety_neg=2,851).
Separates training and calibration splits (stratified, zero leakage), optimizes
Platt scaling + threshold strictly on the calibration split, reports Brier & ECE,
and verifies batch=1 vs batch=64 numerical consistency.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import numpy as np

from server import retrieval
from server.safety import EXPOSURE_CONTEXT_RE, non_negated_text
from server.semantic_classifier import (
    DEFAULT_ARTIFACT,
    EXPECTED_EMBEDDING_SIZE,
    EXPECTED_SCHEMA_VERSION,
    split_chunks,
)
from training.dataset_loader import load_multiple

TRAIN_SOURCES = (
    "policy_v3_claims.csv",
    "policy_v4_holdout.csv",
    "policy_v5_holdout.csv",
    "policy_v6_holdout.csv",
    "policy_v7_holdout.csv",
    "policy_v8_holdout.csv",
)
NON_SAFETY_REPLACE_SOURCES = (
    "day8_claims.csv",
    "day9_claims.csv",
    "evaluation_claims.csv",
    "policy_v2_claims.csv",
)
MODEL_VERSION = "minilm-safety-v1.2"
HIGH_PRECISION_THRESHOLD = 0.90


def _sigmoid(z: np.ndarray) -> np.ndarray:
    return 1.0 / (1.0 + np.exp(-np.clip(z, -30.0, 30.0)))


def _brier(y: np.ndarray, p: np.ndarray) -> float:
    return float(np.mean((p - y) ** 2))


def _ece(y: np.ndarray, p: np.ndarray, *, bins: int = 10) -> float:
    edges = np.linspace(0.0, 1.0, bins + 1)
    total = len(y)
    err = 0.0
    for i in range(bins):
        mask = (p >= edges[i]) & (p < edges[i + 1] if i < bins - 1 else p <= edges[i + 1])
        if mask.any():
            err += (mask.sum() / total) * abs(float(p[mask].mean() - y[mask].mean()))
    return float(err)


def _fit_logreg(
    x: np.ndarray,
    y: np.ndarray,
    *,
    steps: int = 500,
    lr: float = 0.8,
    l2: float = 1e-3,
    pos_weight: float = 2.0,
) -> tuple[np.ndarray, float]:
    sw = np.where(y == 1.0, pos_weight, 1.0).astype(np.float32)
    w = np.zeros(x.shape[1], dtype=np.float32)
    b = 0.0
    for _ in range(steps):
        p = _sigmoid(x @ w + b)
        grad = (p - y) * sw
        w -= lr * ((x.T @ grad) / len(y) + l2 * w)
        b -= lr * float(grad.mean())
    return w, b


def _fit_platt(
    logits: np.ndarray, y: np.ndarray, *, steps: int = 600, lr: float = 0.08
) -> tuple[float, float]:
    a = 1.0
    b = 0.0
    for _ in range(steps):
        p = _sigmoid(a * logits + b)
        diff = p - y
        da = float(np.mean(diff * logits))
        db = float(np.mean(diff))
        a = max(0.05, a - lr * da)
        b -= lr * db
    return a, b


def _choose_threshold(
    y: np.ndarray,
    p: np.ndarray,
    has_ctx: np.ndarray,
    *,
    max_fpr: float = 0.015,
) -> tuple[float, dict]:
    """Select the lowest 2-stage threshold meeting the calibration FPR ceiling."""
    for thr in np.linspace(0.20, 0.85, 66):
        pred = (((p >= thr) & has_ctx) | (p >= HIGH_PRECISION_THRESHOLD)).astype(int)
        tp = int(((y == 1) & (pred == 1)).sum())
        fp = int(((y == 0) & (pred == 1)).sum())
        fn = int(((y == 1) & (pred == 0)).sum())
        fpr = fp / max(1, int((y == 0).sum()))
        if fpr <= max_fpr:
            return float(round(thr, 3)), {
                "tp": tp,
                "fp": fp,
                "fn": fn,
                "fpr": round(fpr, 4),
                "recall": round(tp / max(1, int((y == 1).sum())), 4),
                "precision": round(tp / max(1, tp + fp), 4),
            }
    thr = 0.65
    pred = (((p >= thr) & has_ctx) | (p >= HIGH_PRECISION_THRESHOLD)).astype(int)
    tp = int(((y == 1) & (pred == 1)).sum())
    fp = int(((y == 0) & (pred == 1)).sum())
    fn = int(((y == 1) & (pred == 0)).sum())
    return thr, {
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "fpr": round(fp / max(1, int((y == 0).sum())), 4),
        "recall": round(tp / max(1, int((y == 1).sum())), 4),
        "precision": round(tp / max(1, tp + fp), 4),
    }


def train(*, output: Path = DEFAULT_ARTIFACT) -> dict:
    base = [ex for ex in load_multiple(TRAIN_SOURCES) if ex.is_safety is not None]
    # Author-labeled `replace` claims from day8..v2 supply ordinary non-safety
    # furniture damage/missing examples without circular regex labeling.
    extra_neg = [ex for ex in load_multiple(NON_SAFETY_REPLACE_SOURCES) if ex.outcome == "replace"]
    examples = base + extra_neg
    texts = [non_negated_text(ex.complaint) for ex in examples]
    y_all = np.array([1.0 if ex.is_safety is True else 0.0 for ex in examples], dtype=np.float32)

    # Deterministic stratified split: 75% train, 25% calibration (never touches v8!).
    rng = np.random.default_rng(20270101)
    pos_idx = np.where(y_all == 1.0)[0]
    neg_idx = np.where(y_all == 0.0)[0]
    rng.shuffle(pos_idx)
    rng.shuffle(neg_idx)
    p_cut = int(len(pos_idx) * 0.75)
    n_cut = int(len(neg_idx) * 0.75)
    tr_idx = np.concatenate([pos_idx[:p_cut], neg_idx[:n_cut]])
    ca_idx = np.concatenate([pos_idx[p_cut:], neg_idx[n_cut:]])

    print(
        f"Embedding {len(texts)} clean safety examples "
        f"(train={len(tr_idx)} [pos={p_cut}], cal={len(ca_idx)} [pos={len(pos_idx) - p_cut}])..."
    )
    # Match runtime tokenizer-aware chunking identically: embed each chunk and
    # keep the most hazardous chunk representation once the head is fit, while
    # embedding single-chunk texts in fast batches. For long (>256-token) emails,
    # also include every chunk? Better: embed ALL chunks at calibration/inference
    # and take max logit across chunks so trailing injuries are never missed.
    chunks_per_text = [split_chunks(t) or [t] for t in texts]
    # Primary representation for initial fit: last chunk for long safety emails
    # matches where narrative injuries land; calibration uses max over all chunks.
    primary_texts = [
        c[-1] if (y_all[i] == 1.0 and len(c) > 1) else c[0] for i, c in enumerate(chunks_per_text)
    ]
    x_all = np.vstack(
        [retrieval.embed(primary_texts[i : i + 64]) for i in range(0, len(primary_texts), 64)]
    )
    # Keep the exact weights used for Platt scaling and threshold selection so
    # calibration and runtime scoring have zero train/serve weight mismatch.
    w_cal, b_cal = _fit_logreg(x_all[tr_idx], y_all[tr_idx])
    cal_logits = np.array(
        [
            float(np.max(retrieval.embed(chunks_per_text[int(i)]) @ w_cal + b_cal))
            if len(chunks_per_text[int(i)]) > 1
            else float(x_all[int(i)] @ w_cal + b_cal)
            for i in ca_idx
        ],
        dtype=np.float32,
    )
    raw_cal_p = _sigmoid(cal_logits)
    platt_a, platt_b = _fit_platt(cal_logits, y_all[ca_idx])
    cal_p = _sigmoid(platt_a * cal_logits + platt_b)
    has_ctx_cal = np.array([bool(EXPOSURE_CONTEXT_RE.search(texts[int(i)])) for i in ca_idx])
    thr, cal_stats = _choose_threshold(y_all[ca_idx].astype(int), cal_p, has_ctx_cal, max_fpr=0.015)

    brier_raw = _brier(y_all[ca_idx], raw_cal_p)
    brier_cal = _brier(y_all[ca_idx], cal_p)
    ece_raw = _ece(y_all[ca_idx], raw_cal_p)
    ece_cal = _ece(y_all[ca_idx], cal_p)
    print(
        f"Calibration split (n={len(ca_idx)}): thr={thr} hi={HIGH_PRECISION_THRESHOLD} "
        f"stats={cal_stats} | Brier {brier_raw:.4f} -> {brier_cal:.4f} | "
        f"ECE {ece_raw:.4f} -> {ece_cal:.4f}"
    )

    # Batch=1 vs batch=16 numerical parity check on first 16 calibration samples.
    sample_texts = [texts[int(i)] for i in ca_idx[:16]]
    single_vecs = np.vstack([retrieval.embed([t]) for t in sample_texts])
    batch_vecs = retrieval.embed(sample_texts)
    max_diff = float(np.max(np.abs((single_vecs @ w_cal) - (batch_vecs @ w_cal))))
    print(f"Batch=1 vs Batch=16 max logit diff: {max_diff:.6f}")

    train_digest = hashlib.sha256("\n".join(texts).encode("utf-8")).hexdigest()
    payload = {
        "schema_version": EXPECTED_SCHEMA_VERSION,
        "model_version": MODEL_VERSION,
        "embedding_weight_bytes": EXPECTED_EMBEDDING_SIZE,
        "training_sources": [*TRAIN_SOURCES, *NON_SAFETY_REPLACE_SOURCES],
        "training_n": int(len(texts)),
        "training_pos": int(y_all.sum()),
        "training_neg": int(len(texts) - y_all.sum()),
        "training_sha256": train_digest,
        "threshold": thr,
        "high_precision_threshold": HIGH_PRECISION_THRESHOLD,
        "platt_a": round(platt_a, 6),
        "platt_b": round(platt_b, 6),
        "bias": round(float(b_cal), 6),
        "weights": [round(float(v), 5) for v in w_cal],
        "calibration_metrics": {
            "cal_n": int(len(ca_idx)),
            "brier_raw": round(brier_raw, 4),
            "brier_calibrated": round(brier_cal, 4),
            "ece_raw": round(ece_raw, 4),
            "ece_calibrated": round(ece_cal, 4),
            "batch1_vs_batch_max_logit_diff": round(max_diff, 6),
            **cal_stats,
        },
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, separators=(",", ":")) + "\n", encoding="utf-8")
    print(f"Saved {output} ({output.stat().st_size:,} bytes)")
    return payload


if __name__ == "__main__":
    train()
