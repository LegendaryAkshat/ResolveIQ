"""Freeze labels separately from the implementation under test."""

import csv

import pytest

from training.evaluate_claims import LABELS, evaluate, examples, review_sheet

ROWS = examples()


def test_review_sheet_is_blind(tmp_path):
    assert len(ROWS) == len({r["id"] for r in ROWS}) == len({r["complaint"] for r in ROWS}) == 240
    path = tmp_path / "review.csv"
    review_sheet(path, ROWS)
    with path.open(encoding="utf-8") as f:
        sheet = list(csv.DictReader(f))
    assert len(sheet) == len(ROWS)
    assert all(all(not row[k] for k in LABELS) for row in sheet)
    with pytest.raises(FileExistsError):
        review_sheet(path, ROWS)


@pytest.mark.parametrize("row", ROWS, ids=[r["id"] for r in ROWS])
def test_policy_decisions(row):
    assert evaluate(row) == {k: row[k] for k in LABELS}
