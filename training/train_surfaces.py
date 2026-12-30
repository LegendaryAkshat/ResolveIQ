"""Train the optional surface reviewer on public, checksum-pinned photographs."""

import argparse
import csv
from hashlib import sha256
from io import BytesIO
from pathlib import Path

import numpy as np
from PIL import Image

from server import surfaces, vision
from server.invoice import clean_image
from training.train_vision import training_images

MANIFEST = Path(__file__).with_name("wood_surfaces.csv")
EXTENSION = MANIFEST.with_name("wood_extension.csv")
PACKAGE_PROMPTS = (
    (
        "a photo of a cardboard shipping box or a corrugated carton with packing tape",
        "a close up of a mail parcel in cardboard packaging",
        "a shipment in a cardboard box with a shipping label",
    ),
    (
        "a photo of a shipping label with printed text and barcodes",
        "a photo of an instruction sheet or an invoice",
        "a close up of a printed barcode label with a serial number",
    ),
)


def training_rows():
    with MANIFEST.open(encoding="utf-8") as file:
        yield from csv.DictReader(file)
    with EXTENSION.open(encoding="utf-8") as file:
        for row in csv.DictReader(file):
            if row["split"] == "train":
                yield dict(row, dataset="field")


def read_public(folder: Path):
    """Read only the training manifests, even when test photos share the directory."""
    for row in training_rows():
        raw = (folder / row["dataset"] / row["image"]).read_bytes()
        if sha256(raw).hexdigest() != row["sha256"]:
            raise ValueError(f"Unexpected contents of public image {row['image']}")
        yield raw, row["subtype"] or row["label"], row["dataset"]


def features(raw: bytes) -> np.ndarray:
    with Image.open(BytesIO(clean_image(raw))) as image:
        _, vector = vision.encode(image)
        return vision.defect_features(image, vector)


def ridge(vectors, targets, sample_weight=None):
    """Fit the intercept separately so only feature coefficients are penalized."""
    y = np.asarray(targets, dtype=np.float64)
    mean = np.average(vectors, axis=0, weights=sample_weight)
    offset = np.average(y, axis=0, weights=sample_weight)
    x = vectors - mean
    y = y - offset
    if sample_weight is not None:
        # Normalize weights so the regularization strength stays comparable.
        scale = np.sqrt(sample_weight / sample_weight.mean())
        x *= scale[:, None]
        y *= scale if y.ndim == 1 else scale[:, None]
    gram = x @ x.T + 0.4 * np.eye(len(x))
    weights = x.T @ np.linalg.solve(gram, y)
    return weights, offset - mean @ weights


def fit(wood, labels, originals, original_labels, *, sources):
    # The surface probe selects close-ups. The original model still handles
    # complete products and wide scenes.
    scope, intercept = ridge(
        np.vstack([wood, originals]), np.r_[np.ones(len(wood)), -np.ones(len(originals))]
    )
    # The production-line source contains only damaged wood. Limit its influence
    # on the intact/damaged boundary, retaining all its subtype annotations.
    condition_weight = np.where(sources == "coat", 0.5, 1.0)
    damage, offset = ridge(wood, np.where(labels == "intact", -1, 1), condition_weight)

    # Generic damage annotations teach surface condition only. Do not guess a
    # specific failure type for a photo with only a binary ground truth.
    classes = np.array(surfaces.TYPES)
    selected = np.isin(labels, classes)
    base = np.isin(original_labels, classes)
    known = np.concatenate([labels[selected], original_labels[base]])
    # Dents are scarce. Square-root balancing reduces the scratch bias without
    # giving a few provisional dent annotations the weight of an entire class.
    _, indices, counts = np.unique(known, return_inverse=True, return_counts=True)
    subtype, bias = ridge(
        np.vstack([wood[selected], originals[base]]),
        known[:, None] == classes,
        1 / np.sqrt(counts[indices]),
    )
    return (
        np.column_stack([scope, damage, subtype]).T.astype(np.float32),
        np.r_[intercept, offset, bias].astype(np.float32),
    )


def package_vectors():
    """Encode these prompts once without changing the existing CLIP prompt batch."""
    from tokenizers import Tokenizer

    tokenizer = Tokenizer.from_file(str(vision.TOKENIZER))
    tokenizer.enable_padding(pad_id=49407)
    session = vision.load_model()[0]
    vectors = []
    for prompts in PACKAGE_PROMPTS:
        batch = tokenizer.encode_batch(list(prompts))
        values = {
            "input_ids": np.array([item.ids for item in batch], dtype=np.int64),
            "attention_mask": np.array([item.attention_mask for item in batch], dtype=np.int64),
            "pixel_values": np.zeros((1, 3, 224, 224), np.float32),
        }
        embeddings = session.run(["text_embeds"], values)[0]
        center = embeddings.mean(axis=0)
        vectors.append(center / np.linalg.norm(center))
    return np.array(vectors)


def train(folder: Path, output: Path):
    if not vision.ready():
        raise RuntimeError("Install the pinned CLIP weights with python -m server.download")
    wood, labels, sources = zip(
        *((features(raw), label, source) for raw, label, source in read_public(folder)),
        strict=True,
    )
    original, base = zip(
        *((features(p.read_bytes()), k) for p, k in training_images()), strict=True
    )
    weights, bias = fit(
        np.asarray(wood),
        np.asarray(labels),
        np.asarray(original),
        np.asarray(base),
        sources=np.asarray(sources),
    )
    np.savez(output, weights=weights, bias=bias, packaging=package_vectors())
    print(f"Fitted {len(wood)} public surfaces and {len(original)} original training views.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--output", type=Path, default=surfaces.MODEL)
    args = parser.parse_args()
    train(args.folder, args.output)
