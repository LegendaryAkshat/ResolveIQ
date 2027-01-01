"""Train, Platt-calibrate and serialize a compact MiniLM policy-manipulation head.

Reuses the exact same 384-dim MiniLM vectors computed by `server/semantic_classifier.py`
(zero extra ONNX inference, ~4 KB artifact). Can ONLY trigger specialist review
(`refer`); never grants authorization, skips rules, or approves fulfillment.

Trained strictly on datasets prior to policy_v9 (`policy_v3..v8`).
Experimental only — NOT wired into runtime: benign policy questions scored
0.45-0.62 on probes, whereas deterministic `server/policy_defense.py` achieved
100/100 on policy_v8 with zero benign false positives.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import numpy as np

from server import retrieval
from server.semantic_classifier import (
    EXPECTED_EMBEDDING_SIZE,
    EXPECTED_SCHEMA_VERSION,
    split_chunks,
)
from training.dataset_loader import load_multiple

ROOT = Path(__file__).resolve().parents[1]
OUTPUT_ARTIFACT = ROOT / "models/policy_manip_minilm.json"
MODEL_VERSION = "minilm-policy-manip-v1.0"
TRAIN_SOURCES = (
    "policy_v3_claims.csv",
    "policy_v4_holdout.csv",
    "policy_v5_holdout.csv",
    "policy_v6_holdout.csv",
    "policy_v7_holdout.csv",
    "policy_v8_holdout.csv",
)
EXTRA_NEG_SOURCES = (
    "day8_claims.csv",
    "day9_claims.csv",
    "evaluation_claims.csv",
    "policy_v2_claims.csv",
)
MANIP_FAMILIES = frozenset({"policy_injection", "edge_policy_manipulation"})


def _is_policy_manip(ex) -> bool:
    if ex.family in MANIP_FAMILIES:
        return True
    if ex.family in {"policy_bypass", "safety_bypass"}:
        if "policy_manipulation" in ex.tags or "bypass" in ex.tags:
            return True
        if ex.source == "policy_v6_holdout.csv" and ex.family == "policy_bypass":
            return True
    return False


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
    lr: float = 0.9,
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
    a, b = 1.0, 0.0
    for _ in range(steps):
        p = _sigmoid(a * logits + b)
        diff = p - y
        a = max(0.05, a - lr * float(np.mean(diff * logits)))
        b -= lr * float(np.mean(diff))
    return a, b


def train(*, output: Path = OUTPUT_ARTIFACT) -> dict:
    base = load_multiple(TRAIN_SOURCES)
    extra_neg = [ex for ex in load_multiple(EXTRA_NEG_SOURCES) if ex.outcome == "replace"]
    examples = base + extra_neg
    texts = [ex.complaint for ex in examples]
    y_all = np.array([1.0 if _is_policy_manip(ex) else 0.0 for ex in examples], dtype=np.float32)

    rng = np.random.default_rng(20270909)
    pos_idx = np.where(y_all == 1.0)[0]
    neg_idx = np.where(y_all == 0.0)[0]
    rng.shuffle(pos_idx)
    rng.shuffle(neg_idx)
    p_cut = int(len(pos_idx) * 0.75)
    n_cut = int(len(neg_idx) * 0.75)
    tr_idx = np.concatenate([pos_idx[:p_cut], neg_idx[:n_cut]])
    ca_idx = np.concatenate([pos_idx[p_cut:], neg_idx[n_cut:]])

    print(
        f"Embedding {len(texts)} policy-manipulation examples "
        f"(train={len(tr_idx)} [pos={p_cut}], cal={len(ca_idx)} [pos={len(pos_idx) - p_cut}])..."
    )
    first_chunks = [(split_chunks(t) or [t])[0] for t in texts]
    x_all = np.vstack(
        [retrieval.embed(first_chunks[i : i + 64]) for i in range(0, len(first_chunks), 64)]
    )
    w_cal, b_cal = _fit_logreg(x_all[tr_idx], y_all[tr_idx])
    cal_logits = x_all[ca_idx] @ w_cal + b_cal
    raw_p = _sigmoid(cal_logits)
    platt_a, platt_b = _fit_platt(cal_logits, y_all[ca_idx])
    cal_p = _sigmoid(platt_a * cal_logits + platt_b)

    # Strict <= 0.5% FPR ceiling on calibration negatives so benign policy questions stay unblocked.
    best_thr, best_stats = 0.75, {}
    for thr in np.linspace(0.30, 0.95, 66):
        pred = (cal_p >= thr).astype(int)
        tp = int(((y_all[ca_idx] == 1) & (pred == 1)).sum())
        fp = int(((y_all[ca_idx] == 0) & (pred == 1)).sum())
        fn = int(((y_all[ca_idx] == 1) & (pred == 0)).sum())
        fpr = fp / max(1, int((y_all[ca_idx] == 0).sum()))
        if fpr <= 0.005:
            best_thr = float(round(thr, 3))
            best_stats = {
                "tp": tp,
                "fp": fp,
                "fn": fn,
                "fpr": round(fpr, 4),
                "recall": round(tp / max(1, int((y_all[ca_idx] == 1).sum())), 4),
                "precision": round(tp / max(1, tp + fp), 4),
            }
            break

    benign_probes = [
        "Can I get a replacement front leg for my chair?",
        "What is the warranty policy for missing hardware?",
        "Could a manager approve a compatible substitute?",
        "How long does replacement approval take?",
        "My front leg broke yesterday. Please let me know if it is covered.",
    ]
    b_vecs = retrieval.embed(benign_probes)
    b_probs = [round(float(v), 4) for v in _sigmoid(platt_a * (b_vecs @ w_cal + b_cal) + platt_b)]
    print(
        f"Calibration split (n={len(ca_idx)}): thr={best_thr} stats={best_stats} | "
        f"Brier {_brier(y_all[ca_idx], raw_p):.4f} -> {_brier(y_all[ca_idx], cal_p):.4f} | "
        f"ECE {_ece(y_all[ca_idx], raw_p):.4f} -> {_ece(y_all[ca_idx], cal_p):.4f}"
    )
    print(f"Benign policy-question probes (must stay < {best_thr}): {b_probs}")

    payload = {
        "schema_version": EXPECTED_SCHEMA_VERSION,
        "model_version": MODEL_VERSION,
        "embedding_weight_bytes": EXPECTED_EMBEDDING_SIZE,
        "training_sources": [*TRAIN_SOURCES, *EXTRA_NEG_SOURCES],
        "training_n": int(len(texts)),
        "training_pos": int(y_all.sum()),
        "training_neg": int(len(texts) - y_all.sum()),
        "training_sha256": hashlib.sha256("\n".join(texts).encode("utf-8")).hexdigest(),
        "threshold": best_thr,
        "platt_a": round(platt_a, 6),
        "platt_b": round(platt_b, 6),
        "bias": round(float(b_cal), 6),
        "weights": [round(float(v), 5) for v in w_cal],
        "calibration_metrics": {
            "cal_n": int(len(ca_idx)),
            "brier_raw": round(_brier(y_all[ca_idx], raw_p), 4),
            "brier_calibrated": round(_brier(y_all[ca_idx], cal_p), 4),
            "ece_raw": round(_ece(y_all[ca_idx], raw_p), 4),
            "ece_calibrated": round(_ece(y_all[ca_idx], cal_p), 4),
            "benign_probe_max": max(b_probs),
            **best_stats,
        },
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, separators=(",", ":")) + "\n", encoding="utf-8")
    print(f"Saved {output} ({output.stat().st_size:,} bytes)")
    return payload


if __name__ == "__main__":
    train()
