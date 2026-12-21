"""Rank assembly instructions for a reviewer when exact part matching fails."""

import logging
from functools import cache

import numpy as np

from .catalog import CATALOG, Part
from .download import MODEL_DIR

DIRECTORY = MODEL_DIR / "minilm"
WEIGHTS = DIRECTORY / "model_quantized.onnx"
TOKENIZER = DIRECTORY / "tokenizer.json"


def ready() -> bool:
    return TOKENIZER.is_file() and WEIGHTS.is_file() and WEIGHTS.stat().st_size == 22972370


@cache
def encoder():
    import onnxruntime as ort
    from tokenizers import Tokenizer

    options = ort.SessionOptions()
    options.intra_op_num_threads = 2
    tokenizer = Tokenizer.from_file(str(TOKENIZER))
    tokenizer.enable_truncation(max_length=256)
    tokenizer.enable_padding()
    session = ort.InferenceSession(str(WEIGHTS), options, providers=["CPUExecutionProvider"])
    return tokenizer, session


def embed(texts: list[str]) -> np.ndarray:
    tokenizer, session = encoder()
    entries = tokenizer.encode_batch(texts)
    ids = np.array([item.ids for item in entries], dtype=np.int64)
    mask = np.array([item.attention_mask for item in entries], dtype=np.int64)
    inputs = {"input_ids": ids, "attention_mask": mask, "token_type_ids": np.zeros_like(ids)}
    tokens = session.run(None, inputs)[0]
    # Pool over actual words only. Normalizing makes dot products cosine similarities.
    vectors = (tokens * mask[:, :, None]).sum(axis=1) / mask.sum(axis=1, keepdims=True)
    return vectors / np.linalg.norm(vectors, axis=1, keepdims=True)


@cache
def manual_index(sku: str) -> np.ndarray:
    return embed([part.step.split(" · ")[-1] for part in CATALOG[sku].parts])


def suggest_part(sku: str, complaint: str) -> Part | None:
    """Limit retrieval to this product. A suggestion can never set the order SKU."""
    if not ready():
        return None
    try:
        scores = manual_index(sku) @ embed([complaint])[0]
    except Exception:
        logging.exception("Guide retrieval unavailable")
        return None
    best = int(scores.argmax())
    if scores[best] < 0.50:
        return None
    return CATALOG[sku].parts[best]
