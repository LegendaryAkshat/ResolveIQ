"""Zero-shot image triage. These similarities are signals, not proof of a defect."""

import logging
from functools import cache
from io import BytesIO

import numpy as np
from PIL import Image, ImageOps

from .download import MODEL_DIR
from .models import Photo

WEIGHTS = MODEL_DIR / "model_quantized.onnx"
TOKENIZER = MODEL_DIR / "tokenizer.json"
PROMPTS = (
    "a close up photo of a broken piece of furniture with a crack or split",
    "a photo of undamaged furniture in good condition",
    "a photo of an unrelated object, paper, a person or landscape",
)


def ready() -> bool:
    return TOKENIZER.is_file() and WEIGHTS.is_file() and WEIGHTS.stat().st_size == 153695702


@cache
def load_model():
    import onnxruntime as ort
    from tokenizers import Tokenizer

    options = ort.SessionOptions()
    options.intra_op_num_threads = 2
    session = ort.InferenceSession(str(WEIGHTS), options, providers=["CPUExecutionProvider"])
    tokenizer = Tokenizer.from_file(str(TOKENIZER))
    tokenizer.enable_padding(pad_id=49407)
    entries = tokenizer.encode_batch(list(PROMPTS))
    ids = np.array([item.ids for item in entries], dtype=np.int64)
    mask = np.array([item.attention_mask for item in entries], dtype=np.int64)
    return session, ids, mask


def score_damage(raw: bytes) -> float:
    session, ids, mask = load_model()
    with Image.open(BytesIO(raw)) as image:
        crop = ImageOps.fit(image.convert("RGB"), (224, 224), Image.Resampling.BICUBIC)
    pixels = np.array(crop, dtype=np.float32) / 255
    pixels = (pixels - [0.48145466, 0.4578275, 0.40821073]) / [0.26862954, 0.26130258, 0.27577711]
    inputs = {
        "input_ids": ids,
        "attention_mask": mask,
        "pixel_values": pixels.transpose(2, 0, 1)[None].astype("float32"),
    }
    logits = session.run(["logits_per_image"], inputs)[0][0]
    weights = np.exp(logits - logits.max())
    return float(weights[0] / weights.sum())


def inspect_photo(raw: bytes | None) -> Photo:
    if not raw:
        return Photo()
    if ready():
        try:
            score = score_damage(raw)
            likely = score >= 0.75
            return Photo(
                result="damage" if likely else "unclear",
                detail=(
                    "CLIP favors visible damage."
                    if likely
                    else "CLIP could not confirm visible damage."
                )
                + " Compare the photo with the reported part before deciding.",
                score=round(score, 4),
            )
        except Exception:
            logging.exception("Photo inference failed")
    return Photo(
        result="unavailable", detail="Local model unavailable. Inspect the photo manually."
    )
