"""Regression checks for surface suggestions and evidence handling."""

import csv
from collections import Counter

import numpy as np
import pytest

from server import surfaces
from server.evidence import photo_conflicts
from server.models import Photo
from server.photos import combine
from training import evaluate_surfaces
from training.evaluate_surfaces import EVALUATION, correct
from training.train_surfaces import EXTENSION, MANIFEST, fit, read_public, ridge, training_rows


def measurement(**fields):
    return {
        "package": 20,
        "scope": 0.8,
        "damage": 0.75,
        "types": {"scratch": 0.8, "dent": 0.15, "break": 0.05},
        **fields,
    }


def original():
    return Photo(
        result="damage",
        signal="dent",
        prompt_signal="dent",
        score=0.95,
        class_margin=0.49,
        comparison="similar",
    )


@pytest.mark.parametrize(
    "change,expected",
    [
        ({}, "scratch"),
        ({"damage": -0.3}, "intact"),
        ({"types": {"break": 0.8, "dent": 0.1, "scratch": 0.1}}, "break"),
        ({"types": {"break": 0.5, "dent": 0.01, "scratch": 0.49}}, "uncertain"),
    ],
)
def test_changed_signal_requires_human_review(change, expected):
    photo = original()
    surfaces.review(photo, {"dent": 30}, measurement(**change))
    assert photo.signal == expected and photo.result == "unclear"
    assert photo.score is photo.prompt_signal is photo.class_margin is None
    assert photo.conflict and photo_conflicts(photo, "Damage", "The part broke.")
    assert combine([original(), photo]).result == "unclear"


@pytest.mark.parametrize(
    "surface",
    [
        None,
        measurement(scope=0.49),
        measurement(types={"dent": 0.41, "scratch": 0.5, "break": 0.09}),
        measurement(types={"dent": 0.91, "scratch": 0.07, "break": 0.02}),
    ],
)
def test_weak_or_unchanged_view_preserves_original_evidence(surface):
    photo = original()
    surfaces.review(photo, {"dent": 30}, surface)
    assert photo == original()


@pytest.mark.parametrize("signal", ["hardware", "missing_hardware", "unrelated"])
def test_surface_cannot_reinterpret_non_surface_evidence(signal):
    photo = Photo(signal=signal, result="unclear")
    before = photo.model_copy()
    surfaces.review(photo, {"empty": 28}, measurement())
    assert photo == before


def test_box_or_document_cannot_prove_missing_parts_or_wrong_product():
    photo = Photo(signal="missing_hardware", score=0.96, result="unclear")
    surfaces.review(photo, {"empty": 26}, measurement(package=27))
    assert photo.signal == "missing_hardware"
    surfaces.review(photo, {"empty": 26}, measurement(package=29))
    assert photo.signal == "unrelated" and photo.comparison == "uncertain"
    assert photo.conflict and "packaging" in photo.detail


def test_borderline_condition_preserves_a_possible_mark_without_inventing_one():
    marked = original()
    surfaces.review(marked, {"dent": 30}, measurement(damage=-0.15))
    assert marked.signal == "scratch" and marked.result == "unclear"
    intact = Photo(signal="intact", result="unclear")
    surfaces.review(intact, {"intact": 30}, measurement(damage=-0.15))
    assert intact.signal == "intact"


@pytest.mark.parametrize("signal", ["scratch", "dent"])
def test_tied_surface_evidence_downgrades_even_a_supported_primary_label(signal):
    photo = original()
    photo.signal = signal
    scores = {"dent": 0.48, "scratch": 0.49, "break": 0.03}
    surfaces.review(photo, {signal: 30}, measurement(types=scores))
    assert photo.signal == signal
    assert photo.result == "unclear"
    assert photo.score is photo.class_margin is photo.prompt_signal is None
    assert "side-lit" in photo.conflict
    assert combine([photo, original()]).result == "unclear"


def test_consistent_surface_vote_does_not_erase_evidence_or_promote_weak_evidence():
    for result in ["unclear", "damage"]:
        photo = original()
        photo.result = result
        photo.signal = photo.prompt_signal = "scratch"
        before = photo.model_copy()
        surfaces.review(photo, {"scratch": 30}, measurement())
        assert photo == before


def test_other_product_cannot_be_promoted_to_a_damage_match():
    photo = Photo(signal="intact", comparison="mismatch", result="unclear")
    surfaces.review(photo, {"table": 30}, measurement())
    assert photo.signal == "intact" and photo.comparison == "mismatch"


def test_public_training_manifest_is_unique_and_rejects_substitution(tmp_path):
    with MANIFEST.open(encoding="utf-8") as stream:
        rows = list(csv.DictReader(stream))
    assert Counter(r["dataset"] for r in rows) == {"field": 263, "coat": 125}
    assert len({r["sha256"] for r in rows}) == len(rows)
    target = tmp_path / rows[0]["dataset"] / rows[0]["image"]
    target.parent.mkdir()
    target.write_bytes(b"different photo")
    with pytest.raises(ValueError, match="Unexpected contents"):
        next(read_public(tmp_path))


def test_public_evaluation_is_separate_from_training():
    with MANIFEST.open(encoding="utf-8") as stream:
        training = list(csv.DictReader(stream))
    with EVALUATION.open(encoding="utf-8") as stream:
        evaluation = list(csv.DictReader(stream))
    assert Counter(r["batch"] for r in evaluation) == {"first": 165, "final": 97}
    combined = training + evaluation
    assert len({row["sha256"] for row in combined}) == len(combined)
    assert len({row["image"] for row in combined}) == len(combined)
    assert correct("damage", "scratch")
    assert not correct("break", "scratch")
    assert not correct("damage", "uncertain")
    assert not correct("intact", "uncertain")


def test_binary_damage_labels_do_not_supply_subtype_supervision():
    x = np.eye(6, dtype=np.float32)
    base = np.array(["scratch", "dent", "break"])
    sources = np.array(["field", "field", "field"])
    w, b = fit(x[:3], np.array(["damage", "intact", "damage"]), x[3:], base, sources=sources)
    w2, b2 = fit(x[:3], np.array(["intact", "damage", "intact"]), x[3:], base, sources=sources)
    assert not np.allclose(w[1], w2[1])
    np.testing.assert_array_equal(w[2:], w2[2:])
    np.testing.assert_array_equal(b[2:], b2[2:])


def test_training_and_both_evaluations_are_disjoint():
    with EXTENSION.open(encoding="utf-8") as stream:
        rows = list(csv.DictReader(stream))
    assert Counter(row["split"] for row in rows) == {
        "train": 529,
        "test": 220,
        "replication": 263,
    }
    train = [r for r in rows if r["split"] == "train"]
    test = [r for r in rows if r["split"] == "test"]
    replication = [r for r in rows if r["split"] == "replication"]
    assert all(r["camera"].startswith("iPhone") for r in train)
    assert all(r["camera"] and not r["camera"].startswith("iPhone") for r in test + replication)
    assert all(r["camera"] != "unknown" for r in test)
    assert sum(r["camera"] == "unknown" for r in replication) == 186
    assert all(r["label"] in {"damage", "intact"} for r in rows)
    assert all(r["subtype"] in ("", *surfaces.TYPES) for r in rows)
    assert all(not r["subtype"] or r["label"] == "damage" for r in rows)
    with EVALUATION.open(encoding="utf-8") as stream:
        earlier = list(csv.DictReader(stream))
    training = list(training_rows())
    assert len(training) == 388 + len(train)
    all_rows = training + earlier + test + replication
    for field in ["sha256", "image"]:
        assert len({r[field] for r in all_rows}) == len(all_rows)


@pytest.mark.parametrize(
    "batch, expected",
    [
        ("extension", {"damage": 138, "intact": 82, "scratch": 34, "dent": 15, "break": 35}),
        ("replication", {"damage": 160, "intact": 103, "scratch": 42, "dent": 21, "break": 45}),
    ],
)
def test_evaluation_batch_counts_each_view_once(batch, expected):
    with EXTENSION.open(encoding="utf-8") as stream:
        rows = [
            r
            for r in csv.DictReader(stream)
            if r["split"] == evaluate_surfaces.EXTENSION_SPLITS[batch]
        ]
    counts = Counter(r["label"] for r in rows)
    counts.update(r["subtype"] for r in rows if r["subtype"])
    assert counts == expected


def test_evaluator_rejects_training_split_and_modified_replication_file(tmp_path):
    with pytest.raises(ValueError, match="held-out"):
        evaluate_surfaces.evaluate_extension(tmp_path, "train")
    with EXTENSION.open(encoding="utf-8") as stream:
        first = next(r for r in csv.DictReader(stream) if r["split"] == "replication")
    folder = tmp_path / "field"
    folder.mkdir()
    (folder / first["image"]).write_bytes(b"different photo")
    with pytest.raises(ValueError, match="Unexpected contents"):
        evaluate_surfaces.evaluate_extension(tmp_path, "replication")


@pytest.mark.parametrize("columns", [1, 3])
def test_weighted_ridge_ignores_weight_units_and_fits_the_intercept(columns):
    features = np.zeros((3, 2))
    targets = np.arange(3 * columns).reshape((3, columns)).squeeze()
    weights = np.array([1.0, 2.0, 4.0])
    for scale in (1, 10):
        coef, intercept = ridge(features, targets, weights * scale)
        np.testing.assert_allclose(coef, 0)
        np.testing.assert_allclose(intercept, np.average(targets, weights=weights, axis=0))


def test_surface_measurement_reuses_full_and_detail_embeddings():
    scene, detail = np.eye(512, dtype=np.float32)[:2]
    scores = surfaces.measure(scene, detail)
    reverse = surfaces.measure(detail, scene)
    assert tuple(scores["types"]) == surfaces.TYPES
    assert scores["types"] == reverse["types"]
    assert scores["package"] != reverse["package"]
