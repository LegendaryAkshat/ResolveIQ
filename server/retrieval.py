"""Local evidence retrieval over the retailer's policies and product manuals."""

import logging
import math
import re
from collections import Counter
from functools import cache

import numpy as np

from . import guide_index
from .catalog import CATALOG, COMPATIBLE, DAMAGE, EXCHANGE, MISSING, POLICIES, SOURCING, Part
from .database import Database
from .download import MODEL_DIR
from .models import Source
from .runtime import memory_slot

DIRECTORY = MODEL_DIR / "minilm"
WEIGHTS = DIRECTORY / "model_quantized.onnx"
TOKENIZER = DIRECTORY / "tokenizer.json"


def ready() -> bool:
    return TOKENIZER.is_file() and WEIGHTS.is_file() and WEIGHTS.stat().st_size == 22972370


@cache
def raw_tokenizer():
    """Return an unpadded, untruncated MiniLM tokenizer for exact span chunking."""
    from tokenizers import Tokenizer

    tokenizer = Tokenizer.from_file(str(TOKENIZER))
    tokenizer.no_truncation()
    tokenizer.no_padding()
    return tokenizer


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


@memory_slot(encoder.cache_clear)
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


SOURCES = {
    clause.ref: Source(ref=clause.ref, title=clause.title, text=clause.text) for clause in POLICIES
}
for product in CATALOG.values():
    for part in product.parts:
        SOURCES[part.sku] = Source(
            ref=part.sku,
            product=product.sku,
            title=f"{product.name} · {part.name}",
            text=part.step,
        )

STOP = frozenset(
    re.findall(
        r"\w+",
        "a an and are at be by can do does for from how i in is it my of on or the to what when which with",
    )
)


def terms(text: str) -> set[str]:
    words = set(re.findall(r"[a-z0-9]+", text.lower())) - STOP
    return {word.removesuffix("s") if len(word) > 3 else word for word in words}


def passage(source: Source) -> str:
    return f"{source.title}. {source.text}"


PASSAGES = {ref: passage(source) for ref, source in SOURCES.items()}
INDEX = {ref: terms(passage(source)) for ref, source in SOURCES.items()}
# Map customer vocabulary to existing policy text without altering cited passages.
for clause, keywords in (
    (DAMAGE, "dent dented scratch scratched crack cracked split broken snapped damaged defect"),
    (MISSING, "absent omitted missing incomplete"),
    (COMPATIBLE, "alternative substitute compatible replacement substitution"),
    (EXCHANGE, "exchange whole return"),
    (SOURCING, "supplier sourcing delivery restock"),
):
    INDEX[clause.ref].update(terms(keywords))
for product in CATALOG.values():
    for part in product.parts:
        INDEX[part.sku].update(terms(" ".join(part.aliases)))
FREQUENCY = Counter(term for words in INDEX.values() for term in words)


@cache
def passage_vectors() -> np.ndarray:
    return embed(list(PASSAGES.values()))


def retrieve(
    question: str,
    product: str | None,
    *,
    required: set[str] | None = None,
    database: Database | None = None,
) -> tuple[list[Source], str]:
    """Rank by rare word overlap and MiniLM. Decision citations are constrained by policy and SKU."""
    if product is not None and product not in CATALOG:
        return [], "No local guide"
    query = question.lower()
    codes = set(re.findall(r"\b[a-z]{3}-(?:[a-z]+-)?\d+\b|§\d+\.\d+\b", query))
    if codes - {ref.lower() for ref in (*SOURCES, *CATALOG)} and required is None:
        return [], "Unknown reference"
    named = {sku for sku in CATALOG if sku.lower() in codes}
    if required is None and product and named and product not in named:
        return [], "Different product"
    words = terms(question)
    weights = {w: math.log((len(INDEX) + 1) / (FREQUENCY[w] + 1)) for w in words}
    total = sum(weights.values()) or 1
    similarities = {}
    method = "Keyword search"
    if ready():
        try:
            vector = embed([question])[0]
            remote = (
                guide_index.search(database, PASSAGES, vector)
                if isinstance(database, str)
                else None
            )
            if remote is not None:
                similarities = remote
                method = "MiniLM + keywords (pgvector)"
            else:
                scores = passage_vectors() @ vector
                similarities = dict(zip(SOURCES, scores, strict=True))
                method = "MiniLM + keywords"
        except Exception:
            logging.exception("Vector search unavailable, using the keyword index")
    ranked = []
    for ref, source in SOURCES.items():
        if source.product and product and source.product != product:
            continue
        if required is not None:
            if ref not in required:
                continue
        elif codes and ref.lower() not in codes and source.product not in named:
            continue
        overlap = sum(weights[w] for w in words & INDEX[ref]) / total
        similarity = float(similarities.get(ref, 0))
        exact = ref.lower() in codes or source.product in named
        if required is None and not exact and overlap < 0.15 and similarity < 0.48:
            continue
        score = 2 * (ref.lower() in codes) + overlap + similarity
        ranked.append((score, source))
    ranked.sort(key=lambda pair: (-pair[0], pair[1].ref))
    return [s for _, s in ranked], method
