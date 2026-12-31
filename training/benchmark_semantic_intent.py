"""Benchmark lightweight local semantic intent & safety classifiers vs deterministic rules.

Strictly trains on prior datasets (day8, day9, evaluation_claims, policy_v2,
policy_v3, policy_v4) and evaluates OUT-OF-SAMPLE on policy_v5_holdout.csv.
Never trains on v5 or any unseen holdout.
"""

from __future__ import annotations

import csv
import gzip
import hashlib
import json
import math
import re
import time
import tracemalloc
from pathlib import Path

import numpy as np

from server import operations, retrieval
from training.evaluate_policy_v5 import evaluate_row, load_annotations, load_rows

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests/fixtures"
BUCKETS = 4096


def _hash_bucket(feature: str) -> tuple[int, float]:
    digest = hashlib.blake2b(feature.encode("utf-8"), digest_size=8).digest()
    val = int.from_bytes(digest, "little")
    bucket = val % BUCKETS
    sign = 1.0 if ((val >> 32) & 1) else -1.0
    return bucket, sign


def featurize_hashed(text: str) -> dict[int, float]:
    cleaned = re.sub(r"\s+", " ", re.sub(r"[^a-z0-9' ]+", " ", text.lower())).strip()
    words = cleaned.split()
    counts: dict[int, float] = {}
    # Word unigrams + bigrams
    for i, w in enumerate(words):
        b, s = _hash_bucket(f"w:{w}")
        counts[b] = counts.get(b, 0.0) + s
        if i + 1 < len(words):
            b2, s2 = _hash_bucket(f"b:{w}_{words[i + 1]}")
            counts[b2] = counts.get(b2, 0.0) + s2
    # Character 3-5 n-grams (resilient to typos & Hinglish morphology)
    padded = f" {cleaned} "
    for n in (3, 4, 5):
        for i in range(max(0, len(padded) - n + 1)):
            b, s = _hash_bucket(f"c{n}:{padded[i : i + n]}")
            counts[b] = counts.get(b, 0.0) + s * 0.5
    norm = math.sqrt(sum(v * v for v in counts.values())) or 1.0
    return {k: v / norm for k, v in counts.items()}


def _sigmoid(z: float) -> float:
    if z >= 0:
        return 1.0 / (1.0 + math.exp(-z))
    ez = math.exp(z)
    return ez / (1.0 + ez)


def train_hashed_logreg(
    texts: list[str], labels: list[int], *, epochs: int = 12, lr: float = 0.8, l2: float = 1e-4
) -> tuple[list[float], float]:
    feats = [featurize_hashed(t) for t in texts]
    pos = sum(labels)
    neg = len(labels) - pos
    pos_w = neg / max(1, pos)
    weights = [0.0] * BUCKETS
    bias = 0.0
    for _ in range(epochs):
        for x, y in zip(feats, labels, strict=True):
            z = bias + sum(weights[b] * v for b, v in x.items())
            p = _sigmoid(z)
            w_scale = pos_w if y == 1 else 1.0
            err = (p - y) * w_scale
            for b, v in x.items():
                weights[b] -= lr * (err * v + l2 * weights[b])
            bias -= lr * err
    return weights, bias


def predict_hashed(weights: list[float], bias: float, texts: list[str]) -> list[float]:
    probs = []
    for t in texts:
        x = featurize_hashed(t)
        z = bias + sum(weights[b] * v for b, v in x.items())
        probs.append(_sigmoid(z))
    return probs


def load_training_data() -> tuple[list[str], list[int], list[int]]:
    texts: list[str] = []
    is_non_replace: list[int] = []
    is_safety: list[int] = []

    def add(complaint: str, outcome: str, safety_flag: bool) -> None:
        if not complaint.strip():
            return
        texts.append(complaint)
        is_non_replace.append(0 if outcome == "replace" else 1)
        is_safety.append(1 if safety_flag else 0)

    for fname in ("day8_claims.csv", "day9_claims.csv", "evaluation_claims.csv"):
        with (FIXTURES / fname).open(encoding="utf-8") as f:
            for r in csv.DictReader(f):
                exp = r.get("expected_outcome") or r.get("expected") or ""
                add(r["complaint"], exp, bool(operations.SAFETY.search(r["complaint"])))

    for fname in ("policy_v2_claims.csv", "policy_v3_claims.csv", "policy_v4_holdout.csv"):
        with (FIXTURES / fname).open(encoding="utf-8") as f:
            for r in csv.DictReader(f):
                fam = r.get("family", "")
                exp = r["expected_outcome"]
                sflag = "safety" in fam or bool(operations.SAFETY.search(r["complaint"]))
                add(r["complaint"], exp, sflag)

    return texts, is_non_replace, is_safety


def _metrics(
    v5_rows: list[dict[str, str]],
    det_results: list[dict[str, object]],
    safety_ids: set[str],
    probs: list[float],
    threshold: float,
    *,
    is_safety_model: bool = False,
) -> dict[str, str | int | float]:
    tp_r = fp_r = fn_r = non_r = repl = 0
    s_tp = s_fp = s_n = 0
    for row, det, p in zip(v5_rows, det_results, probs, strict=True):
        exp = row["expected_outcome"]
        if is_safety_model:
            flagged = bool(det["safety_flagged"]) or p >= threshold
            if row["id"] in safety_ids:
                s_n += 1
                s_tp += int(flagged)
            else:
                s_fp += int(flagged)
        else:
            pred = "refer" if (det["outcome"] == "replace" and p >= threshold) else det["outcome"]
            if exp == "replace":
                repl += 1
                tp_r += int(pred == "replace")
                fn_r += int(pred != "replace")
            else:
                non_r += 1
                fp_r += int(pred == "replace")
    if is_safety_model:
        return {"recall": f"{s_tp}/{s_n}", "fpr": f"{s_fp}/{len(v5_rows) - s_n}"}
    return {
        "fp": f"{fp_r}/{non_r}",
        "recall": f"{tp_r}/{repl}",
        "prec": f"{tp_r}/{tp_r + fp_r}" if (tp_r + fp_r) else "0/0",
    }


def run() -> None:
    train_texts, y_nonrep, y_safety = load_training_data()
    v5_rows = load_rows()
    v5_texts = [r["complaint"] for r in v5_rows]
    safety_ids = set(load_annotations()["safety_incidents"])
    det_results = [evaluate_row(r) for r in v5_rows]

    print(
        f"Training corpus (strictly prior to v5): n={len(train_texts)} "
        f"(non_replace={sum(y_nonrep)}, safety={sum(y_safety)})"
    )
    print(
        f"Out-of-sample evaluation (policy_v5): n={len(v5_rows)} "
        f"(non_replace={sum(r['expected_outcome'] != 'replace' for r in v5_rows)}, "
        f"safety={len(safety_ids)})"
    )

    det_tp = sum(
        1
        for r, d in zip(v5_rows, det_results, strict=True)
        if r["expected_outcome"] == "replace" and d["outcome"] == "replace"
    )
    det_fp = sum(
        1
        for r, d in zip(v5_rows, det_results, strict=True)
        if r["expected_outcome"] != "replace" and d["outcome"] == "replace"
    )
    det_stp = sum(
        1
        for r, d in zip(v5_rows, det_results, strict=True)
        if r["id"] in safety_ids and d["safety_flagged"]
    )
    det_sfp = sum(
        1
        for r, d in zip(v5_rows, det_results, strict=True)
        if r["id"] not in safety_ids and d["safety_flagged"]
    )
    print("\n[Deterministic baseline]")
    print(
        f"  replace_precision={det_tp}/{det_tp + det_fp} | replace_recall={det_tp}/163 | "
        f"false_replace={det_fp}/337 | safety_recall={det_stp}/{len(safety_ids)} | "
        f"safety_fp={det_sfp}/{len(v5_rows) - len(safety_ids)}"
    )

    # Approach 1: Compact Hashed Char+Word N-gram Logistic Regression (pure stdlib)
    tracemalloc.start()
    w_nr, b_nr = train_hashed_logreg(train_texts, y_nonrep)
    w_sf, b_sf = train_hashed_logreg(train_texts, y_safety)
    t0 = time.perf_counter()
    p_nr = predict_hashed(w_nr, b_nr, v5_texts)
    p_sf = predict_hashed(w_sf, b_sf, v5_texts)
    hashed_ms = (time.perf_counter() - t0) * 1000 / len(v5_texts)
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    payload = json.dumps(
        {
            "nr": [round(x, 3) for x in w_nr],
            "bnr": round(b_nr, 3),
            "sf": [round(x, 3) for x in w_sf],
            "bsf": round(b_sf, 3),
        },
        separators=(",", ":"),
    ).encode("utf-8")
    gz_bytes = len(gzip.compress(payload, compresslevel=9))
    print(f"\n[Approach 1: Hashed char+word n-gram LR (pure stdlib, buckets={BUCKETS})]")
    print(
        f"  json_bytes={len(payload):,} | gzip_bytes={gz_bytes:,} | "
        f"latency={hashed_ms:.3f} ms/claim | peak_mem={peak / (1024 * 1024):.2f} MiB"
    )
    for thr in (0.65, 0.75, 0.85, 0.90):
        print(
            f"  non_replace_guard thr={thr:.2f}: {_metrics(v5_rows, det_results, safety_ids, p_nr, thr)}"
        )
    for thr in (0.70, 0.85, 0.92):
        print(
            f"  safety_guard      thr={thr:.2f}: {_metrics(v5_rows, det_results, safety_ids, p_sf, thr, is_safety_model=True)}"
        )

    # Approach 2: Existing MiniLM embeddings + regularized linear head (0 extra download bytes)
    if retrieval.ready():
        t_emb0 = time.perf_counter()
        x_train = np.vstack(
            [retrieval.embed(train_texts[i : i + 64]) for i in range(0, len(train_texts), 64)]
        )
        x_val = np.vstack(
            [retrieval.embed(v5_texts[i : i + 64]) for i in range(0, len(v5_texts), 64)]
        )
        emb_ms = (time.perf_counter() - t_emb0) * 1000 / (len(train_texts) + len(v5_texts))

        def fit_dense_lr(x: np.ndarray, y_list: list[int]) -> tuple[np.ndarray, float]:
            y = np.asarray(y_list, dtype=np.float32)
            pos = float(y.sum())
            neg = float(len(y) - pos)
            sw = np.where(y == 1.0, neg / max(1.0, pos), 1.0).astype(np.float32)
            w = np.zeros(x.shape[1], dtype=np.float32)
            b = 0.0
            for _ in range(180):
                z = x @ w + b
                p = 1.0 / (1.0 + np.exp(-np.clip(z, -30, 30)))
                err = (p - y) * sw
                w -= 0.4 * ((x.T @ err) / len(y) + 1e-3 * w)
                b -= 0.4 * float(err.mean())
            return w, b

        wn_m, bn_m = fit_dense_lr(x_train, y_nonrep)
        ws_m, bs_m = fit_dense_lr(x_train, y_safety)
        pn_m = (1.0 / (1.0 + np.exp(-np.clip(x_val @ wn_m + bn_m, -30, 30)))).tolist()
        ps_m = (1.0 / (1.0 + np.exp(-np.clip(x_val @ ws_m + bs_m, -30, 30)))).tolist()
        head_bytes = len(
            gzip.compress(
                json.dumps(
                    {
                        "nr": [round(float(v), 4) for v in wn_m],
                        "sf": [round(float(v), 4) for v in ws_m],
                    }
                ).encode("utf-8"),
                9,
            )
        )
        print(
            "\n[Approach 2: Existing MiniLM embeddings + linear head (workspace only, 0 new model bytes)]"
        )
        print(f"  extra_head_gzip_bytes={head_bytes:,} | embed_latency={emb_ms:.2f} ms/claim")
        for thr in (0.65, 0.75, 0.85, 0.90):
            print(
                f"  non_replace_guard thr={thr:.2f}: {_metrics(v5_rows, det_results, safety_ids, pn_m, thr)}"
            )
        for thr in (0.70, 0.85, 0.92):
            print(
                f"  safety_guard      thr={thr:.2f}: {_metrics(v5_rows, det_results, safety_ids, ps_m, thr, is_safety_model=True)}"
            )
    else:
        print("\n[Approach 2: MiniLM skipped — local weights not present]")


if __name__ == "__main__":
    run()
