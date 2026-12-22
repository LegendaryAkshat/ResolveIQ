"""Run the synthetic photo benchmark without saving claims or sending images."""

import csv
from pathlib import Path

from server import vision
from server.invoice import clean_image

FIXTURES = Path(__file__).resolve().parents[1] / "tests/fixtures/vision"
FOLDERS = {
    "development": vision.PUBLIC / "inspection",
    "validation": FIXTURES,
    "evaluation": FIXTURES,
}


def examples(split: str):
    with (FIXTURES / "labels.csv").open(encoding="utf-8") as source:
        for row in csv.DictReader(source):
            if row["split"] == split:
                yield FOLDERS[split] / (row["image"] + ".webp"), row


def evaluate(split: str):
    hits = wrong_product = flagged = false_alarms = supported = total = 0
    print(f"\n{split}: image | expected | predicted | prompt score | cosine | comparison | result")
    for path, row in examples(split):
        photo = vision.inspect_photo(clean_image(path.read_bytes()), row["sku"])
        if photo.score is None or photo.similarity is None:
            raise RuntimeError(f"Inference or comparison failed for {path}")
        mismatch = row["mismatch"] == "1"
        alarm = photo.comparison == "mismatch"
        total += 1
        hits += photo.signal == row["signal"]
        wrong_product += mismatch
        flagged += alarm and mismatch
        false_alarms += alarm and not mismatch
        supported += photo.result == "damage"
        print(
            path.stem,
            row["signal"],
            photo.signal,
            photo.score,
            photo.similarity,
            photo.comparison,
            photo.result,
            sep=" | ",
        )
    print(
        f"Exact signal {hits}/{total}, mismatches detected {flagged}/{wrong_product}, "
        f"false mismatch flags {false_alarms}/{total - wrong_product}, "
        f"strong damage evidence {supported}/{total}"
    )


if __name__ == "__main__":
    if not vision.ready():
        raise SystemExit("Install local models with python -m server.download first.")
    for split in FOLDERS:
        evaluate(split)
