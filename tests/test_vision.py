from collections import Counter
from io import BytesIO

import numpy as np
import pytest
from PIL import Image

from server import vision
from server.catalog import CATALOG
from server.invoice import clean_image
from training.evaluate_vision import FOLDERS, examples
from training.train_vision import fit, training_images

SAMPLES = vision.PUBLIC / "inspection"


def test_benchmark_splits_are_distinct():
    seen = set()
    for split in FOLDERS:
        rows = list(examples(split))
        assert len(rows) == (32 if split == "fresh" else 16)
        assert sum(row["mismatch"] == "1" for _, row in rows) == 2
        for path, row in rows:
            assert row["sku"] in CATALOG
            raw = path.read_bytes()
            assert raw not in seen
            seen.add(raw)
            clean_image(raw)


@pytest.mark.parametrize("name,expected", [("short", True), ("full", False), ("screws", False)])
def test_four_bay_tray(name, expected):
    with Image.open(SAMPLES / f"{name}.webp") as image:
        assert vision.empty_bay(image) == expected


@pytest.fixture
def model(monkeypatch):
    # Exercise the real scoring, comparison and safety gates even without ONNX in CI.
    logits = dict.fromkeys([*vision.EVIDENCE, *vision.CATEGORIES], 0.0)
    logits.update(crack=30, chair=29)
    monkeypatch.setattr(vision, "ready", lambda: True)
    monkeypatch.setattr(vision, "predict_defect", lambda image, vector: ("break", 0.6))
    monkeypatch.setattr(vision, "encode", lambda image: (logits, np.array([1.0, 0.0])))
    monkeypatch.setattr(vision, "reference_vector", lambda path: np.array([0.8, 0.6]))
    return logits


def test_strong_damage_needs_a_consistent_product_and_subtype(model):
    raw = (SAMPLES / "fracture.webp").read_bytes()
    assert vision.inspect_photo(raw, "AAR-01").result == "damage"
    wrong = vision.inspect_photo(raw, "NOL-03")
    assert wrong.comparison == "mismatch"
    assert wrong.result == "unclear"
    assert "dining chair" in wrong.detail and "sofa" in wrong.detail
    model["dent"] = 31.3
    assert vision.inspect_photo(raw, "AAR-01").result == "unclear"
    model["intact"] = 29.9
    assert vision.inspect_photo(raw, "AAR-01").result == "unclear"


def test_unusable_images_do_not_support_damage(model, monkeypatch):
    blank = BytesIO()
    Image.new("RGB", (128, 128)).save(blank, "JPEG")
    assert vision.inspect_photo(blank.getvalue(), "AAR-01").signal == "uncertain"
    monkeypatch.setattr(vision, "reference_vector", lambda path: np.array([0.0, 1.0]))
    photo = vision.inspect_photo((SAMPLES / "snapped.webp").read_bytes(), "AAR-01")
    assert photo.comparison == "uncertain" and photo.result == "unclear"


@pytest.mark.skipif(not vision.ready(), reason="Install CLIP for the photo smoke test")
@pytest.mark.parametrize(
    "name,signal",
    [
        ("fracture", "break"),
        ("scratches", "scratch"),
        ("dent", "dent"),
        ("short", "missing_hardware"),
        ("full", "hardware"),
        ("sofa", "intact"),
    ],
)
def test_photo_examples_with_local_model(name, signal):
    raw = clean_image((SAMPLES / f"{name}.webp").read_bytes())
    photo = vision.inspect_photo(raw, "AAR-01")
    assert photo.signal == signal
    if name == "sofa":
        assert photo.comparison == "mismatch"
        assert photo.result == "unclear"


def test_training_images_are_disjoint_from_held_out_images():
    images = list(training_images())
    training = {path.read_bytes() for path, _ in images}
    assert len(training) == len(images) == 50
    assert {label for _, label in images} == set(vision.CLASSES)
    for split in ("validation", "evaluation", "fresh"):
        for path, _ in examples(split):
            assert path.read_bytes() not in training
    assert Counter(row["signal"] for _, row in examples("fresh")) == dict.fromkeys(
        vision.CLASSES, 8
    )


def test_bundled_weights_and_fit():
    weights, bias = vision.load_defect_model()
    assert weights.shape == (512, 4) and bias.shape == (4,)
    assert np.isfinite(weights).all() and np.isfinite(bias).all()
    features = np.eye(4)
    labels = np.array([1, 2, 3, 0])
    weights, bias = fit(features, labels)
    np.testing.assert_array_equal((features @ weights + bias).argmax(axis=1), labels)


@pytest.mark.parametrize(
    "label,margin,expected",
    [
        ("break", 0.02, "uncertain"),
        ("break", 0.12, "break"),
        ("scratch", 0.8, "scratch"),
        ("intact", 0.85, "intact"),
    ],
)
def test_weak_or_conflicting_classifier_cannot_pass_damage_gate(
    model, monkeypatch, label, margin, expected
):
    monkeypatch.setattr(vision, "predict_defect", lambda image, vector: (label, margin))
    photo = vision.inspect_photo((SAMPLES / "fracture.webp").read_bytes(), "AAR-01")
    assert photo.prompt_signal == "break" and photo.score > 0.9
    assert photo.class_margin == margin and photo.signal == expected
    assert photo.result == "unclear"


@pytest.mark.skipif(not vision.ready(), reason="Install CLIP for the defect regression set")
def test_previously_missed_damage():
    for path, row in examples("evaluation"):
        if row["signal"] not in {"dent", "scratch", "break"}:
            continue
        photo = vision.inspect_photo(clean_image(path.read_bytes()), row["sku"])
        assert photo.signal == row["signal"], path
        if photo.signal != photo.prompt_signal:
            assert photo.result == "unclear"
