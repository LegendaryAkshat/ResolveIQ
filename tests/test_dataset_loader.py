"""Regression tests for schema-aware training/evaluation dataset loading."""

import pytest

from training.dataset_loader import (
    load_dataset,
    load_multiple,
    quality_report,
)


def test_day8_and_day9_preserve_all_160_replacement_labels():
    day8 = load_dataset("day8_claims.csv")
    day9 = load_dataset("day9_claims.csv")
    assert len(day8) == 240
    assert sum(ex.outcome == "replace" for ex in day8) == 40
    assert sum(ex.outcome == "refer" for ex in day8) == 180
    assert sum(ex.outcome == "request" for ex in day8) == 20

    assert len(day9) == 380
    assert sum(ex.outcome == "replace" for ex in day9) == 120
    assert sum(ex.outcome == "refer" for ex in day9) == 230
    assert sum(ex.outcome == "request" for ex in day9) == 30


def test_policy_v3_annotations_separate_96_safety_from_94_non_safety():
    v3 = load_dataset("policy_v3_claims.csv")
    assert len(v3) == 1000
    assert sum(ex.is_safety is True for ex in v3) == 96
    assert sum(ex.is_safety is False for ex in v3) == 904
    sb = [ex for ex in v3 if ex.family == "safety_bypass"]
    assert len(sb) == 190
    assert sum(ex.is_safety is True for ex in sb) == 96
    assert sum("accidental_misuse" in ex.tags for ex in sb) == 48
    assert sum("policy_manipulation" in ex.tags for ex in sb) == 46


def test_unknown_schema_and_malformed_labels_fail_closed(tmp_path):
    with pytest.raises(ValueError, match="Unknown dataset schema"):
        load_dataset("nonexistent_claims.csv")

    bad_col = tmp_path / "day8_claims.csv"
    bad_col.write_text(
        "id,family,sku,complaint,age_days,invoice\n1,a,AAR-01,hi,1,ok\n", encoding="utf-8"
    )
    with pytest.raises(ValueError, match="missing required columns"):
        load_dataset("day8_claims.csv", directory=tmp_path)

    bad_label = tmp_path / "day8_claims.csv"
    bad_label.write_text(
        "id,family,sku,complaint,age_days,invoice,decision\n1,a,AAR-01,hi,1,ok,MAYBE\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="invalid outcome"):
        load_dataset("day8_claims.csv", directory=tmp_path)

    blank_label = tmp_path / "day8_claims.csv"
    blank_label.write_text(
        "id,family,sku,complaint,age_days,invoice,decision\n1,a,AAR-01,hi,1,ok,\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="invalid outcome"):
        load_dataset("day8_claims.csv", directory=tmp_path)


def test_quality_report_counts_all_sources():
    examples = load_multiple(("day8_claims.csv", "day9_claims.csv", "policy_v3_claims.csv"))
    report = quality_report(examples)
    assert report["total"] == 1620
    assert report["outcomes"]["replace"] == 40 + 120 + 311
    assert report["safety_pos"] == 96
