from collections import Counter
from io import BytesIO

import numpy as np
import pytest
from PIL import Image

from server import vision
from server.catalog import CATALOG
from server.invoice import clean_image
from server.models import Photo
from training.evaluate_vision import FIXTURES, FOLDERS, examples
from training.train_vision import fit, training_images

SAMPLES = vision.PUBLIC / "inspection"


def test_benchmark_splits_are_distinct():
    seen = set()
    for split in FOLDERS:
        rows = list(examples(split))
        assert len(rows) == (32 if split in {"fresh", "surface", "holdout"} else 16)
        assert sum(row["mismatch"] == "1" for _, row in rows) == (
            4 if split in {"surface", "holdout"} else 2
        )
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


def test_scattered_fasteners_are_not_a_tray_with_a_vacancy():
    occupied = (45, 120, 35)
    gap = (14, 180, 10)
    loose = (45, 120, 12)
    assert vision.vacant_slot([occupied, gap, occupied, occupied])
    assert not vision.vacant_slot([loose, gap, loose, occupied])
    assert not vision.vacant_slot([occupied, gap, occupied])
    with Image.open(FIXTURES / "208.webp") as image:
        assert not vision.empty_bay(image)


@pytest.fixture
def model(monkeypatch):
    # Exercise the real scoring, comparison and safety gates even without ONNX in CI.
    monkeypatch.setattr(vision.surfaces, "measure", lambda scene, detail: None)
    logits = dict.fromkeys(vision.PROMPTS, 0.0)
    logits.update(crack=30, chair=29)
    monkeypatch.setattr(vision, "ready", lambda: True)
    monkeypatch.setattr(vision, "predict_defect", lambda vector: ("break", 0.6))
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


def test_wide_view_needs_evidence_beyond_the_product_shape(model):
    raw = (SAMPLES / "snapped.webp").read_bytes()
    model.update(crack=24, intact=28, broken_chair=32, intact_chair=32.5)
    assert vision.inspect_photo(raw, "AAR-01").result == "unclear"
    model["intact_chair"] = 30
    assert vision.inspect_photo(raw, "AAR-01").result == "damage"
    assert vision.inspect_photo(raw, "NOL-03").result == "unclear"


def test_weak_hardware_prompt_cannot_confirm_damage(model, monkeypatch):
    model.update(crack=24, empty=27, hardware=26.8, intact=26.7, cabinet=29)
    raw = (SAMPLES / "dent.webp").read_bytes()
    monkeypatch.setattr(vision, "predict_defect", lambda vector: ("dent", 0.5))
    photo = vision.inspect_photo(raw, "VED-05")
    assert photo.signal == "dent" and photo.result == "unclear"
    monkeypatch.setattr(vision, "predict_defect", lambda vector: ("dent", 0.1))
    assert vision.inspect_photo(raw, "VED-05").signal == "uncertain"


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
    assert len(training) == len(images) == 130
    assert {label for _, label in images} == set(vision.CLASSES)
    for split in FOLDERS.keys() - {"development"}:
        for path, _ in examples(split):
            assert path.read_bytes() not in training
    for split in ("surface", "holdout"):
        assert Counter(row["signal"] for _, row in examples(split)) == {
            "break": 4,
            "dent": 10,
            "scratch": 10,
            "intact": 8,
        }
    assert Counter(row["signal"] for _, row in examples("fresh")) == dict.fromkeys(
        vision.CLASSES, 8
    )
    assert Counter(row["signal"] for _, row in examples("audit")) == dict.fromkeys(
        vision.CLASSES, 4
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
    monkeypatch.setattr(vision, "predict_defect", lambda vector: (label, margin))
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


@pytest.mark.parametrize(
    "joint,scene,detail,expected",
    [
        ("intact", ("break", 0.24), ("intact", 0.28), "break"),
        ("dent", ("intact", 0.03), ("dent", 0.11), "dent"),
        ("scratch", ("intact", 0.01), ("scratch", 0.22), "scratch"),
        ("dent", ("break", 0.42), ("dent", 0.33), "uncertain"),
        ("dent", ("intact", 0.01), ("scratch", 0.29), "uncertain"),
        ("intact", ("break", 0.09), ("intact", 0.2), "uncertain"),
    ],
)
def test_close_calls_are_suggestions_only(joint, scene, detail, expected):
    logits = dict.fromkeys(vision.PROMPTS, 0.0)
    logits.update(crack=30, chair=29)
    votes = {"combined": (joint, 0.03), "scene": scene, "detail": detail, "lower": scene}
    photo = vision.classify_scores(
        logits, vision.rank_prompts(logits), votes.__getitem__, lambda: False, lambda: 0
    )
    assert photo.signal == expected
    assert photo.result == "unclear"


@pytest.mark.parametrize(
    "lead,center,vacant,expected",
    [
        (0.3, 4.5, False, "hardware"),
        (0.3, 4.5, True, "missing_hardware"),
        (0.3, 0.1, False, "missing_hardware"),
        (5.1, 4.5, False, "missing_hardware"),
    ],
)
def test_empty_packet_needs_clear_counterevidence(lead, center, vacant, expected):
    logits = dict.fromkeys(vision.PROMPTS, 0.0)
    logits.update(empty=29 + lead, hardware=29)
    photo = vision.classify_scores(
        logits,
        vision.rank_prompts(logits),
        lambda _: pytest.fail("Not a defect"),
        lambda: vacant,
        lambda: center,
    )
    assert photo.signal == expected
    assert photo.result == "unclear"


def test_unfamiliar_view_is_not_evidence_of_a_different_product(model):
    vector = np.array([0.6, 0.0])
    photo = Photo(signal="intact")
    vision.compare(vector, "AAR-01", photo, model)
    assert photo.similarity < 0.60
    assert photo.comparison == "uncertain"


@pytest.mark.parametrize("signal", ["dent", "scratch", "intact"])
def test_surface_detail_cannot_identify_a_different_product(model, signal):
    model.update(chair=24, table=29, scratch=30)
    photo = Photo(signal=signal)
    vision.compare(np.array([1.0, 0.0]), "AAR-01", photo, model)
    assert photo.similarity > 0.72
    assert photo.comparison == "uncertain"


def test_competing_categories_can_rule_out_claim_without_naming_a_winner(model):
    model.update(chair=23, desk=29, table=28.5)
    photo = Photo(signal="intact")
    vision.compare(np.array([1.0, 0.0]), "AAR-01", photo, model)
    assert photo.comparison == "mismatch"
    assert "dining chair" in photo.detail and "writing desk" not in photo.detail


@pytest.mark.parametrize(
    "alternative,signal,flagged",
    [
        (0.90, "intact", True),
        (0.82, "intact", False),
        (None, "intact", False),
        (0.90, "scratch", False),
        (0.90, "hardware", False),
    ],
)
def test_borderline_product_mismatch_needs_catalog_support(alternative, signal, flagged):
    logits = dict.fromkeys(vision.PROMPTS, 0.0)
    logits.update(chair=26, sofa=28.2)
    photo = Photo(signal=signal, similarity=0.81)
    vision.compare_scores("chair", photo, logits, {"sofa": alternative}.get)
    assert (photo.comparison == "mismatch") == flagged


@pytest.mark.parametrize("claimed, other", [("desk", "table"), ("table", "desk")])
@pytest.mark.parametrize(
    "alternative,expected", [(None, "uncertain"), (0.79, "uncertain"), (0.91, "mismatch")]
)
def test_desk_and_table_need_catalog_evidence(claimed, other, alternative, expected):
    logits = dict.fromkeys(vision.PROMPTS, 0.0)
    logits.update({claimed: 24.5, other: 28.0})
    photo = Photo(signal="intact", similarity=0.84)
    vision.compare_scores(claimed, photo, logits, {other: alternative}.get)
    assert photo.comparison == expected


@pytest.mark.parametrize(
    "detail,gap,vacant,expected",
    [
        ("dent", 0.2, False, "dent"),
        ("dent", 0.19, False, "hardware"),
        ("scratch", 0.4, False, "hardware"),
        ("dent", 0.4, True, "missing_hardware"),
    ],
)
def test_fitting_near_a_dent_needs_consistent_surface_evidence(detail, gap, vacant, expected):
    logits = dict.fromkeys(vision.PROMPTS, 0.0)
    logits.update(hardware=27, dent=26.5, intact=26, empty=25)
    votes = {"scene": ("dent", 0.6), "detail": (detail, gap), "combined": ("dent", 0.4)}
    photo = vision.classify_scores(
        logits, vision.rank_prompts(logits), votes.__getitem__, lambda: vacant, lambda: 0
    )
    assert photo.signal == expected
    assert photo.result == "unclear"


def test_clear_hardware_skips_extra_surface_classification():
    logits = dict.fromkeys(vision.PROMPTS, 0.0)
    logits.update(hardware=30, dent=29)
    photo = vision.classify_scores(
        logits, vision.rank_prompts(logits), {}.__getitem__, lambda: False, lambda: 0
    )
    assert photo.signal == "hardware"


def test_a_generic_chair_prompt_does_not_rule_out_an_armchair():
    logits = dict.fromkeys(vision.PROMPTS, 0.0)
    logits.update(chair=31.0, lounge=25.4)
    photo = Photo(signal="intact", similarity=0.88)
    vision.compare_scores("lounge", photo, logits, {"chair": 0.87}.get)
    assert photo.comparison == "uncertain"


def test_small_category_advantage_is_inconclusive(model):
    model.update(chair=27, sofa=29)
    photo = Photo(signal="intact")
    vision.compare(np.array([0.7, 0.0]), "AAR-01", photo, model)
    assert photo.comparison == "uncertain"


@pytest.mark.skipif(not vision.ready(), reason="Install CLIP for the original false alerts")
@pytest.mark.parametrize(
    "split, image_ids",
    [
        ("fresh", {"39", "45", "50", "51", "52", "56", "60", "63"}),
        ("surface", {"65", "66", "67", "71", "72", "75", "85", "87", "89", "90"}),
        ("holdout", {"98", "101", "113", "122"}),
        ("blind", {"186", "191"}),
    ],
)
def test_previous_false_alerts_and_surface_errors(split, image_ids):
    selected = [(path, row) for path, row in examples(split) if path.stem in image_ids]
    assert len(selected) == len(image_ids)
    for path, row in selected:
        photo = vision.inspect_photo(clean_image(path.read_bytes()), row["sku"])
        assert photo.signal == row["signal"], path
        assert (photo.comparison == "mismatch") == (row["mismatch"] == "1"), path
        assert photo.result == "unclear", path
