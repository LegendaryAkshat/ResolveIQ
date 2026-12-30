"""Compare surface suggestions on fixed public images without starting the API."""

import argparse
import csv
from collections import Counter
from hashlib import sha256
from pathlib import Path
from unittest.mock import patch

from server import surfaces, vision
from server.invoice import clean_image

EVALUATION = Path(__file__).with_name("wood_evaluation.csv")


def correct(label: str, signal: str | None) -> bool:
    # The smartphone dataset has binary condition labels. Do not infer a subtype.
    if label == "damage":
        return signal in surfaces.TYPES
    return label == signal


def compare(raw: bytes):
    # Capture the primary decision before the surface review, using the same
    # image decoding, CLIP features and catalog in both arms.
    primary = None
    review = surfaces.review

    def record(photo, logits, surface):
        nonlocal primary
        primary = photo.model_copy()
        review(photo, logits, surface)

    with patch.object(surfaces, "review", record):
        result = vision.inspect_photo(clean_image(raw), "AAR-01")
    if result.result == "unavailable":
        raise RuntimeError("Photo inference failed")
    # Blank or unfocused photos are rejected before either classifier.
    return (primary or result).signal, result.signal


def evaluate(folder: Path, batch: str):
    if not vision.ready():
        raise RuntimeError("Install the pinned CLIP weights with python -m server.download")
    counts, before, after = Counter(), Counter(), Counter()
    with EVALUATION.open(encoding="utf-8") as file:
        for row in csv.DictReader(file):
            if row["batch"] != batch:
                continue
            path = folder / row["dataset"] / row["image"]
            raw = path.read_bytes()
            if sha256(raw).hexdigest() != row["sha256"]:
                raise ValueError(f"Unexpected contents of public image {path.name}")
            old, new = compare(raw)
            label = row["label"]
            counts[label] += 1
            before[label] += correct(label, old)
            after[label] += correct(label, new)

    for label, n in sorted(counts.items()):
        print(f"{label} | original {before[label]}/{n} | reviewed {after[label]}/{n}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--batch", choices=["first", "final"], default="final")
    args = parser.parse_args()
    evaluate(args.folder, args.batch)
