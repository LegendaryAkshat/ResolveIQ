"""Unit and integration tests for the local calibrated MiniLM safety classifier."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime
from pathlib import Path

import numpy as np

from server import operations, retrieval
from server.catalog import service_stock
from server.investigation import investigate
from server.models import Claim, Invoice, Photo
from server.semantic_classifier import (
    DEFAULT_ARTIFACT,
    clear_cache,
    load_model,
    predict_safety,
    split_chunks,
    validate_artifact,
)


def _valid_payload() -> dict:
    return {
        "schema_version": 1,
        "model_version": "test-v1",
        "embedding_weight_bytes": 22972370,
        "threshold": 0.5,
        "platt_a": 1.2,
        "platt_b": -0.3,
        "bias": 0.0,
        "weights": [0.0] * 384,
    }


def test_default_artifact_loads_and_validates():
    clear_cache()
    model, err = load_model(DEFAULT_ARTIFACT)
    assert err is None
    assert model is not None
    assert model.weights.shape == (384,)
    assert np.all(np.isfinite(model.weights))
    assert 0.05 <= model.threshold <= 0.99
    assert model.platt_a > 0


def test_missing_and_corrupt_artifacts_fail_safe(tmp_path: Path):
    clear_cache()
    missing = tmp_path / "does_not_exist.json"
    res = predict_safety("The chair broke and hurt my wrist.", artifact_path=missing)
    assert res.available is False
    assert res.flagged is False
    assert res.error and res.error.startswith("artifact_missing:")

    corrupt = tmp_path / "corrupt.json"
    corrupt.write_text("{not valid json", encoding="utf-8")
    res_c = predict_safety("Test complaint", artifact_path=corrupt)
    assert res_c.available is False
    assert res_c.flagged is False
    assert res_c.error and res_c.error.startswith("artifact_invalid:")


def test_validate_artifact_rejects_bad_schema_dims_nan_and_bounds():
    cases = [
        {"schema_version": 99},
        {"embedding_weight_bytes": 123},
        {"weights": [0.0] * 100},
        {"weights": [float("nan")] * 384},
        {"platt_a": 0.0},
        {"platt_a": -1.0},
        {"threshold": 0.01},
        {"threshold": 1.0},
        {"bias": float("inf")},
    ]
    for patch in cases:
        payload = _valid_payload() | patch
        raw = json.dumps(payload, allow_nan=True).encode("utf-8")
        try:
            validate_artifact(payload, raw_bytes=raw)
        except ValueError:
            continue
        raise AssertionError(f"Expected ValueError for patch {patch}")


def test_split_chunks_preserves_trailing_hazard_beyond_256_tokens():
    filler = " ".join(["The desk arrived in cardboard packaging with standard padding."] * 40)
    tail = "When I opened the drawer, a sharp metal bracket sliced my finger and caused bleeding."
    long_text = f"{filler} {tail}"
    chunks = split_chunks(long_text)
    assert len(chunks) >= 2
    assert tail in chunks[-1]


def test_predict_safety_handles_long_text_and_skip_semantic_parity():
    claim = Claim(
        customer="Test Buyer",
        order="ORD-SEM1",
        product="AAR-01",
        complaint="One front leg cracked during normal sitting and my ankle was bruised.",
    )
    inv = Invoice(order="ORD-SEM1", product="AAR-01", purchased=date(2026, 12, 25), method="Text")
    photo = Photo(
        result="damage",
        signal="break",
        comparison="similar",
        score=0.9,
        similarity=0.84,
        detail="Cracked leg.",
    )
    f_det = investigate(
        claim, inv, photo, date(2026, 12, 28), service_stock(), local_only=True, skip_semantic=True
    )
    f_hyb = investigate(
        claim, inv, photo, date(2026, 12, 28), service_stock(), local_only=True, skip_semantic=False
    )
    assert f_det.outcome == "refer" and f_det.safety_source == "rules"
    assert f_hyb.outcome == "refer" and f_hyb.options == []
    assert f_hyb.safety_source in {"rules", "hybrid"}

    now = datetime(2026, 12, 28, 12, 0, tzinfo=UTC)
    case = {
        "status": "Escalated",
        "created": now.isoformat(),
        "complaint": "Normal sounding text.",
        "finding": f_hyb.model_dump() | {"safety_source": "minilm"},
        "events": [],
        "contact": {},
    }
    tri = operations.triage(case, now)
    assert tri["priority"] == "Urgent"
    assert tri["manager"] is True
    assert round((tri["target"] - now).total_seconds() / 3600) == 4


def test_minilm_unavailable_falls_back_cleanly(monkeypatch):
    monkeypatch.setattr(retrieval, "ready", lambda: False)
    res = predict_safety("The chair broke.")
    assert res.available is False
    assert res.flagged is False
    assert res.error == "minilm_unavailable"
