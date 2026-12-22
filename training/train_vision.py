"""Fit a small regularized linear classifier on frozen, local CLIP features."""

import csv
from io import BytesIO
from pathlib import Path

import numpy as np
from PIL import Image

from server import vision
from server.catalog import PRODUCTS
from server.invoice import clean_image
from training.evaluate_vision import examples


def training_images():
    folder = Path(__file__).parent / "vision"
    with (folder / "labels.csv").open(encoding="utf-8") as source:
        for row in csv.DictReader(source):
            yield folder / (row["image"] + ".webp"), row["signal"]
    for path, row in examples("development"):
        if row["signal"] in vision.CLASSES:
            yield path, row["signal"]
    for product in PRODUCTS:
        yield vision.PUBLIC / "products" / (product.image + ".webp"), "intact"


def fit(features: np.ndarray, labels: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    # Solve in sample space since there are many more features than examples.
    mean = features.mean(axis=0)
    centered = features - mean
    targets = np.eye(len(vision.CLASSES))[labels]
    prior = targets.mean(axis=0)
    gram = centered @ centered.T
    weights = centered.T @ np.linalg.solve(gram + 0.1 * np.eye(len(labels)), targets - prior)
    return weights, prior - mean @ weights


def train():
    features, labels = [], []
    for path, label in training_images():
        with Image.open(BytesIO(clean_image(path.read_bytes()))) as image:
            _, vector = vision.encode(image)
            features.append(vision.defect_features(image, vector))
        labels.append(vision.CLASSES.index(label))
    weights, bias = fit(np.asarray(features, dtype=np.float64), np.asarray(labels))
    np.savez(vision.DEFECT_MODEL, classes=vision.CLASSES, weights=weights, bias=bias)
    print(f"Fitted {len(labels)} images and saved {vision.DEFECT_MODEL.name}")


if __name__ == "__main__":
    train()
