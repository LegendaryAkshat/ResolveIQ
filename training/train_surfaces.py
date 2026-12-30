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


def read_public(folder: Path):
    """Only the listed source images are eligible. Never scan the folder for new files."""
    with MANIFEST.open(encoding="utf-8") as file:
        for row in csv.DictReader(file):
            path = folder / row["dataset"] / row["image"]
            raw = path.read_bytes()
            if sha256(raw).hexdigest() != row["sha256"]:
                raise ValueError(f"Unexpected contents of public image {row['image']}")
            yield raw, row["subtype"] or row["label"]


def features(raw: bytes) -> np.ndarray:
    with Image.open(BytesIO(clean_image(raw))) as image:
        _, vector = vision.encode(image)
        return vision.defect_features(image, vector)


def ridge(vectors, targets):
    """Fit the intercept separately so only feature coefficients are penalized."""
    mean = vectors.mean(axis=0)
    x = vectors - mean
    y = np.asarray(targets, dtype=np.float64)
    gram = x @ x.T + 0.4 * np.eye(len(x))
    weights = x.T @ np.linalg.solve(gram, y - y.mean(axis=0))
    return weights, y.mean(axis=0) - mean @ weights


def fit(wood, labels, originals, original_labels):
    # The surface probe selects close-ups. The original model still handles
    # complete products and wide scenes.
    scope, intercept = ridge(
        np.vstack([wood, originals]), np.r_[np.ones(len(wood)), -np.ones(len(originals))]
    )
    damage, offset = ridge(wood, np.where(labels == "intact", -1, 1))

    # Generic damage annotations teach surface condition only. Do not guess a
    # specific failure type for a photo with only a binary ground truth.
    classes = np.array(surfaces.TYPES)
    selected = np.isin(labels, classes)
    base = np.isin(original_labels, classes)
    known = np.concatenate([labels[selected], original_labels[base]])
    subtype, bias = ridge(np.vstack([wood[selected], originals[base]]), known[:, None] == classes)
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
    wood, labels = zip(*((features(raw), label) for raw, label in read_public(folder)), strict=True)
    original, base = zip(
        *((features(p.read_bytes()), k) for p, k in training_images()), strict=True
    )
    weights, bias = fit(
        np.asarray(wood), np.asarray(labels), np.asarray(original), np.asarray(base)
    )
    np.savez(output, weights=weights, bias=bias, packaging=package_vectors())
    print(f"Fitted {len(wood)} public surfaces and {len(original)} original training views.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--output", type=Path, default=surfaces.MODEL)
    args = parser.parse_args()
    train(args.folder, args.output)
