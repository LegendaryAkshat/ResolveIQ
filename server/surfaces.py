"""Use real wood-surface examples to review a photo without authorizing replacements."""

from functools import cache
from pathlib import Path

import numpy as np

from .models import Photo

MODEL = Path(__file__).parent / "assets" / "surfaces.npz"
TYPES = ("break", "scratch", "dent")


@cache
def parameters():
    with np.load(MODEL, allow_pickle=False) as data:
        return data["weights"], data["bias"], data["packaging"]


def measure(scene: np.ndarray, detail: np.ndarray) -> dict:
    weights, bias, packaging = parameters()
    scope, damage, *subtypes = weights @ ((scene + detail) / 2) + bias
    return {
        "package": float(np.max(packaging @ scene)) * 100,
        "scope": float(scope),
        "damage": float(damage),
        "types": dict(zip(TYPES, map(float, subtypes), strict=True)),
    }


def review(photo: Photo, logits: dict, surface: dict | None) -> None:
    """Only change a suggestion when the additional evidence warrants a review."""
    if not surface:
        return
    # A shipping label or sealed parcel cannot show the condition of the
    # product inside. Do not mistake this for proof of a different product.
    if surface["package"] >= max(27, max(logits.values()) + 2):
        signal = "unrelated"
        detail = "This looks like packaging or paperwork. Request a photo of the product itself."
        photo.comparison = "uncertain"
    else:
        if (
            surface["scope"] < 0.5
            or photo.signal in {"hardware", "missing_hardware", "unrelated"}
            or photo.comparison == "mismatch"
        ):
            return
        # Signed ridge scores. Require a clear negative before dismissing
        # a possible mark. A borderline score cannot overturn an intact view.
        if surface["damage"] < -0.20:
            signal = "intact"
            detail = "No clear surface damage in this view. Ask for another angle to confirm."
        elif surface["damage"] < 0 and photo.signal == "intact":
            return
        else:
            scores = surface["types"]
            signal = max(scores, key=scores.get)
            # A narrow lead over a competing label is not enough to overturn
            # the original classifier when both see a plausible defect.
            if photo.signal in scores and scores[signal] - scores[photo.signal] < 0.15:
                return
            if sorted(scores.values())[-2] > scores[signal] - 0.05:
                signal = "uncertain"
                detail = "Two surface defects look similar. Request another angle."
            else:
                name = {"break": "crack or break", "scratch": "scratch or scuff", "dent": "dent"}
                detail = (
                    f"Possible {name[signal]} in a surface close-up. Verify the part and damage."
                )
        if photo.signal == signal:
            return

    # The old margin and prompt score describe a different label. Never reuse
    # them as confidence for this new suggestion, even on a catalog match.
    photo.signal = signal
    photo.detail = detail
    photo.conflict = detail
    photo.score = photo.class_margin = photo.prompt_signal = None
    photo.result = "unclear"
