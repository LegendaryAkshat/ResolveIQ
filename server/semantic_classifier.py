"""Runtime loader and scorer for the local calibrated MiniLM safety classifier.

Reuses `server/retrieval.py` (zero extra model download, 100% local & private).
Handles complaints longer than MiniLM's 256-token window via overlapping
sentence-aware chunks so safety concerns near the end are never truncated.

Fail-safe guarantee: missing, corrupted, or incompatible classifier artifacts
never break investigation or bypass deterministic `server/safety.py` checks.
"""

from __future__ import annotations

import hashlib
import json
import logging
import math
import re
from dataclasses import dataclass
from functools import cache
from pathlib import Path

import numpy as np

from . import retrieval
from .safety import EXPOSURE_CONTEXT_RE, non_negated_text

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_ARTIFACT = ROOT / "models/safety_minilm.json"
ARTIFACT_SHA256 = "7091d75d7743a4cf24a1177f31982561ced63705603794e453bdb92ab2f37420"
EXPECTED_SCHEMA_VERSION = 1
EXPECTED_DIM = 384
EXPECTED_EMBEDDING_SIZE = 22972370
CHUNK_MAX_TOKENS = 256
CHUNK_SPECIAL_TOKENS = 2  # [CLS] and [SEP]
CHUNK_CONTENT_TOKENS = CHUNK_MAX_TOKENS - CHUNK_SPECIAL_TOKENS
CHUNK_OVERLAP_TOKENS = 48


@dataclass(frozen=True)
class SafetyModel:
    model_version: str
    threshold: float
    high_precision_threshold: float
    weights: np.ndarray
    bias: float
    platt_a: float
    platt_b: float
    sha256: str


@dataclass(frozen=True)
class SemanticSafetyResult:
    available: bool
    flagged: bool
    probability: float | None = None
    raw_logit: float | None = None
    chunks: int = 0
    model_version: str | None = None
    error: str | None = None


def _fallback_chunks(text: str, *, max_chars: int = 400, overlap: int = 80) -> list[str]:
    step = max(1, max_chars - overlap)
    out = []
    for start in range(0, len(text), step):
        piece = text[start : start + max_chars].strip()
        if piece:
            out.append(piece)
        if start + max_chars >= len(text):
            break
    return out


def split_chunks(
    text: str,
    *,
    max_tokens: int = CHUNK_MAX_TOKENS,
    overlap_tokens: int = CHUNK_OVERLAP_TOKENS,
) -> list[str]:
    """Split text using the real MiniLM tokenizer so every token fits <= 256.

    Reserves 2 slots for special tokens ([CLS]/[SEP]) and slices character spans
    from the original text via tokenizer offsets so Unicode, SKUs, OCR noise,
    and unusually long tokens are never silently dropped or truncated.
    """
    cleaned = re.sub(r"\s+", " ", text).strip()
    if not cleaned:
        return []
    if not retrieval.ready():
        return _fallback_chunks(cleaned)
    raw_tok = retrieval.raw_tokenizer()
    encoded = raw_tok.encode(cleaned)
    total = len(encoded.ids)
    if total <= max_tokens:
        return [cleaned]
    content_limit = max(16, max_tokens - CHUNK_SPECIAL_TOKENS)
    # Strip leading [CLS] and trailing [SEP] special-token offsets.
    spans = [
        offset
        for mask, offset in zip(encoded.special_tokens_mask, encoded.offsets, strict=True)
        if mask == 0 and offset[1] > offset[0]
    ]
    if not spans:
        return _fallback_chunks(cleaned)
    chunks: list[str] = []
    start_idx = 0
    while start_idx < len(spans):
        end_idx = min(len(spans), start_idx + content_limit)
        # Re-check exact re-encoded length so subword merges/splits at slice
        # boundaries never exceed max_tokens (including [CLS] and [SEP]).
        while end_idx > start_idx:
            piece = cleaned[spans[start_idx][0] : spans[end_idx - 1][1]].strip()
            if piece and len(raw_tok.encode(piece).ids) <= max_tokens:
                chunks.append(piece)
                break
            end_idx -= 1
        else:
            # Extremely rare single multi-byte token fallback: emit safely sliced substring.
            piece = cleaned[spans[start_idx][0] : spans[start_idx][1]].strip()
            if piece:
                chunks.append(piece[:content_limit])
            end_idx = start_idx + 1
        if end_idx >= len(spans):
            break
        start_idx = max(start_idx + 1, end_idx - overlap_tokens)
    return chunks


def _sigmoid(z: float) -> float:
    if z >= 0:
        return 1.0 / (1.0 + math.exp(-z))
    ez = math.exp(z)
    return ez / (1.0 + ez)


def validate_artifact(payload: dict, *, raw_bytes: bytes) -> SafetyModel:
    """Validate artifact schema, metadata, dimension and finite numerical weights."""
    if payload.get("schema_version") != EXPECTED_SCHEMA_VERSION:
        raise ValueError(f"Unsupported safety artifact schema: {payload.get('schema_version')!r}")
    if payload.get("embedding_weight_bytes") != EXPECTED_EMBEDDING_SIZE:
        raise ValueError("Incompatible MiniLM embedding artifact size metadata")
    raw_w = payload.get("weights")
    if not isinstance(raw_w, list) or len(raw_w) != EXPECTED_DIM:
        raise ValueError(f"Expected {EXPECTED_DIM} weights; got {type(raw_w).__name__}")
    weights = np.asarray(raw_w, dtype=np.float32)
    if not np.all(np.isfinite(weights)):
        raise ValueError("Safety classifier weights contain NaN or Inf")
    bias = float(payload["bias"])
    platt_a = float(payload.get("platt_a", 1.0))
    platt_b = float(payload.get("platt_b", 0.0))
    threshold = float(payload["threshold"])
    high_precision_threshold = float(payload.get("high_precision_threshold", 0.90))
    if not all(
        math.isfinite(v) for v in (bias, platt_a, platt_b, threshold, high_precision_threshold)
    ):
        raise ValueError("Safety classifier scalar parameters contain non-finite values")
    if not (0.05 <= threshold <= 0.99) or not (0.50 <= high_precision_threshold <= 0.999):
        raise ValueError(f"Safety classifier threshold out of safe bounds: {threshold}")
    if platt_a <= 0:
        raise ValueError(f"Calibration slope platt_a must be positive: {platt_a}")
    return SafetyModel(
        model_version=str(payload["model_version"]),
        threshold=threshold,
        high_precision_threshold=high_precision_threshold,
        weights=weights,
        bias=bias,
        platt_a=platt_a,
        platt_b=platt_b,
        sha256=hashlib.sha256(raw_bytes).hexdigest(),
    )


@cache
def _load_cached(path_str: str) -> tuple[SafetyModel | None, str | None]:
    path = Path(path_str)
    if not path.is_file():
        return None, f"artifact_missing:{path.name}"
    try:
        raw = path.read_bytes()
        if path == DEFAULT_ARTIFACT.resolve():
            digest = hashlib.sha256(raw.replace(b"\r\n", b"\n")).hexdigest()
            if digest != ARTIFACT_SHA256:
                raise ValueError("Unexpected safety model checksum")
        payload = json.loads(raw.decode("utf-8"))
        return validate_artifact(payload, raw_bytes=raw), None
    except Exception as exc:
        logging.warning("MiniLM safety classifier disabled due to invalid artifact: %s", exc)
        return None, f"artifact_invalid:{exc}"


def clear_cache() -> None:
    _load_cached.cache_clear()


def load_model(path: Path = DEFAULT_ARTIFACT) -> tuple[SafetyModel | None, str | None]:
    return _load_cached(str(path.resolve()))


def predict_safety(
    complaint: str,
    *,
    artifact_path: Path = DEFAULT_ARTIFACT,
) -> SemanticSafetyResult:
    """Return calibrated safety probability (max over overlapping chunks).

    Never raises: missing/corrupted artifacts or unavailable MiniLM return
    `available=False` so deterministic `server/safety.py` remains authoritative.
    """
    model, err = load_model(artifact_path)
    if model is None:
        return SemanticSafetyResult(available=False, flagged=False, error=err)
    if not retrieval.ready():
        return SemanticSafetyResult(available=False, flagged=False, error="minilm_unavailable")
    try:
        cleaned = non_negated_text(complaint)
        chunks = split_chunks(cleaned)
        if not chunks:
            return SemanticSafetyResult(
                available=True,
                flagged=False,
                probability=0.0,
                raw_logit=0.0,
                chunks=0,
                model_version=model.model_version,
            )
        vectors = retrieval.embed(chunks)
        logits = vectors @ model.weights + model.bias
        best_logit = float(np.max(logits))
        cal_prob = _sigmoid(model.platt_a * best_logit + model.platt_b)
        has_context = bool(EXPOSURE_CONTEXT_RE.search(cleaned))
        flagged = (cal_prob >= model.threshold and has_context) or (
            cal_prob >= model.high_precision_threshold
        )
        return SemanticSafetyResult(
            available=True,
            flagged=flagged,
            probability=round(cal_prob, 6),
            raw_logit=round(best_logit, 6),
            chunks=len(chunks),
            model_version=model.model_version,
        )
    except Exception as exc:
        logging.warning("MiniLM safety inference unavailable, using deterministic rules: %s", exc)
        return SemanticSafetyResult(available=False, flagged=False, error=f"inference_error:{exc}")
