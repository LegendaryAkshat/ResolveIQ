"""Run the synthetic photo benchmark without saving claims or sending images."""

import argparse
import csv
from collections import Counter
from pathlib import Path

from server import vision
from server.invoice import clean_image

FIXTURES = Path(__file__).resolve().parents[1] / "tests/fixtures/vision"
FOLDERS = {
    "development": vision.PUBLIC / "inspection",
    "validation": FIXTURES,
    "evaluation": FIXTURES,
    "fresh": FIXTURES,
    "surface": FIXTURES,
    "holdout": FIXTURES,
    "audit": FIXTURES,
    "browser": FIXTURES,
    "release": FIXTURES,
    "blind": FIXTURES,
    "generalization": FIXTURES,
    "unseen": FIXTURES,
}


def examples(split: str):
    with (FIXTURES / "labels.csv").open(encoding="utf-8") as source:
        for row in csv.DictReader(source):
            if row["split"] == split:
                yield FOLDERS[split] / (row["image"] + ".webp"), row


def evaluate(split: str):
    correct, counts, comparisons = Counter(), Counter(), Counter()
    hits = wrong_product = flagged = false_alarms = supported = total = 0
    print(f"\n{split}: image | expected | predicted | prompt score | cosine | comparison | result")
    for path, row in examples(split):
        photo = vision.inspect_photo(clean_image(path.read_bytes()), row["sku"])
        if photo.score is None or photo.similarity is None:
            raise RuntimeError(f"Inference or comparison failed for {path}")
        mismatch = row["mismatch"] == "1"
        comparisons[photo.comparison] += 1
        alarm = photo.comparison == "mismatch"
        total += 1
        label = row["signal"]
        counts[label] += 1
        correct[label] += photo.signal == label
        hits += photo.signal == label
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
    print(", ".join(f"{key} {count}" for key, count in sorted(comparisons.items())))
    print(", ".join(f"{key} {correct[key]}/{counts[key]}" for key in sorted(counts)))
    print(
        f"Exact signal {hits}/{total}, mismatches detected {flagged}/{wrong_product}, "
        f"false mismatch flags {false_alarms}/{total - wrong_product}, "
        f"strong damage evidence {supported}/{total}"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--split", choices=FOLDERS, help="Evaluate just one image set")
    args = parser.parse_args()
    if not vision.ready():
        raise SystemExit("Install local models with python -m server.download first.")
    for split in [args.split] if args.split else FOLDERS:
        evaluate(split)
