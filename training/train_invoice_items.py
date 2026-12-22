# /// script
# requires-python = ">=3.12,<3.14"
# dependencies = ["pypdf==7.4.2", "numpy==2.5.5", "scikit-learn==1.10.0"]
# ///
"""Train and evaluate ResolveIQ's local text-PDF line-item extractor.

uv run --script training/train_invoice_items.py PATH_TO_DATASET_ZIP_OR_DIRECTORY
Model and aggregate metrics go into .models/invoice-items. No case database is opened.
"""

import argparse
import hashlib
import json
import sys
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path, PurePosixPath
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from server import invoice_items as extractor  # noqa: E402

SPLITS = ("train", "validation", "test")


class Dataset:
    def __init__(self, path: Path):
        self.path = path.resolve()
        self.archive = None if path.is_dir() else ZipFile(path)

    def read(self, name):
        path = PurePosixPath(name)
        if path.is_absolute() or ".." in path.parts or "\\" in name or ":" in name:
            raise ValueError("Invalid dataset member")
        if self.archive:
            return self.archive.read(name)
        file = (self.path / name).resolve()
        if not file.is_relative_to(self.path):
            raise ValueError("Dataset file outside root")
        return file.read_bytes()

    def records(self, name):
        for row in self.read(name).decode("utf-8-sig").splitlines():
            if row.strip():
                yield json.loads(row)

    def close(self):
        if self.archive:
            self.archive.close()


def targets(doc):
    return [
        (
            int(it["page"]),
            extractor.normalized(it["model"]),
            extractor.normalized(it["description"]),
        )
        for it in doc["items"]
    ]


def load_index(data):
    groups = {s: [] for s in SPLITS}
    names, checksums = set(), set()
    product_splits = {}
    for doc in data.records("labels.jsonl"):
        file, split = doc["file"], doc["split"]
        if split not in groups or not file.startswith(split + "/") or not doc["items"]:
            raise ValueError(f"Unexpected split or empty target for {file}")
        if file in names or doc["sha256"] in checksums:
            raise ValueError(f"Duplicate file or PDF content at {file}")
        names.add(file)
        checksums.add(doc["sha256"])
        for _, model, description in targets(doc):
            if not model or not description:
                raise ValueError(f"Missing product field in {file}")
            if product_splits.setdefault(model.casefold(), split) != split:
                raise ValueError("Product model crosses dataset splits")
        groups[split].append(doc)
    if not all(groups.values()):
        raise ValueError("Expected train, validation and test partitions")

    # Annotations are used exclusively for training. Held-out input is always the PDF alone.
    train_names = {d["file"] for d in groups["train"]}
    fields = {}
    for page in data.records("annotations.jsonl"):
        if page["file"] not in train_names:
            continue
        key = page["file"], page["page"]
        if key in fields:
            raise ValueError(f"Duplicate annotations for {key}")
        fields[key] = page["fields"]
    return groups, fields


def supervised_page(doc, page, number, fields):
    labels = [0] * len(page.spans)
    matched = defaultdict(list)
    for field in fields:
        key = field["key"]
        if not key.startswith("items."):
            continue
        _, index, kind = key.split(".")
        if kind not in ("model", "description"):
            continue
        value = extractor.normalized(field["text"])
        left, top, _, bottom = field["box"]
        matches = [
            i
            for i, s in enumerate(page.spans)
            if s.text == value and abs(s.x - left) < 2 and top - 1 <= s.y <= bottom + 2
        ]
        if len(matches) != 1 or labels[matches[0]]:
            raise ValueError(f"Cannot align {key} in {doc['file']}, page {number}")
        labels[matches[0]] = extractor.CLASSES.index(kind)
        matched[int(index), kind].append(value)
    for j, (p, m, d) in enumerate(targets(doc)):
        if p != number:
            continue
        if matched[j, "model"] != [m] or " ".join(matched[j, "description"]) != d:
            raise ValueError(f"Annotations disagree with labels in {doc['file']}, item {j}")
    return labels


def pdf_input(data, doc):
    raw = data.read(doc["file"])
    if hashlib.sha256(raw).hexdigest() != doc["sha256"]:
        raise ValueError("PDF hash mismatch for " + doc["file"])
    return raw


def pdfs(data, docs, workers):
    with ProcessPoolExecutor(max_workers=workers) as pool:
        # Read a bounded batch. The child processes get PDF bytes, never label files.
        for offset in range(0, len(docs), 64):
            batch = docs[offset : offset + 64]
            pages = pool.map(extractor.read_pages, (pdf_input(data, d) for d in batch), chunksize=4)
            for doc, parsed in zip(batch, pages, strict=True):
                if len(parsed) != doc["pages"]:
                    raise ValueError("Unexpected page count for " + doc["file"])
                yield doc, parsed


def export_forest(clf):
    trees = []
    for estimator in clf.estimators_:
        tr = estimator.tree_
        nodes = []
        for j in range(tr.node_count):
            if tr.children_left[j] == -1:
                values = tr.value[j, 0]
                nodes.append([round(float(v / values.sum()), 9) for v in values])
            else:
                nodes.append(
                    [
                        int(tr.feature[j]),
                        float(tr.threshold[j]),
                        int(tr.children_left[j]),
                        int(tr.children_right[j]),
                    ]
                )
        trees.append(nodes)
    return dict(
        format=extractor.FORMAT,
        classes=list(extractor.CLASSES),
        features=list(extractor.FEATURES),
        trees=trees,
    )


def fit(data, docs, fields, workers):
    import numpy as np
    from sklearn.ensemble import RandomForestClassifier

    x, y = [], []
    for n, (doc, pages) in enumerate(pdfs(data, docs, workers), 1):
        for number, page in enumerate(pages, 1):
            labels = supervised_page(doc, page, number, fields[doc["file"], number])
            x.extend(extractor.features(page))
            y.extend(labels)
        if n % 100 == 0:
            print(f"Aligned {n}/{len(docs)} training invoices", flush=True)
    X = np.asarray(x, dtype=np.float32)
    if set(y) != {0, 1, 2}:
        raise ValueError("Need all three span classes")
    classifier = RandomForestClassifier(
        n_estimators=32,
        min_samples_leaf=2,
        max_depth=14,
        random_state=42,
        n_jobs=workers,
        class_weight="balanced_subsample",
    )
    classifier.fit(X, y)
    model = export_forest(classifier)
    # Check the portable inference format against the training library.
    subset = X[::19]
    predicted = [extractor.score(v, model["trees"]) for v in subset.tolist()]
    if not np.allclose(predicted, classifier.predict_proba(subset), atol=1e-7):
        raise ValueError("Forest serialization mismatch")
    counts = {name: y.count(i) for i, name in enumerate(extractor.CLASSES)}
    print(
        f"Fitted {len(model['trees'])} trees on {len(y)} text spans. Counts {counts}",
        flush=True,
    )
    return model, counts


def evaluate(data, docs, model, workers, thresholds):
    results = {t: Counter() for t in thresholds}
    for doc, pages in pdfs(data, docs, workers):
        scores = [extractor.classify(p, model) for p in pages]
        actual = targets(doc)
        for threshold in thresholds:
            predicted = []
            review = False
            for page, (p, s) in enumerate(zip(pages, scores, strict=True), 1):
                found, partial = extractor.pair_items(p, s, threshold, page)
                review |= partial or not p.spans
                predicted.extend((r["page"], r["model_number"], r["description"]) for r in found)
            r = results[threshold]
            r["invoices"] += 1
            r["pages"] += len(pages)
            r["flagged"] += int(review or not predicted)
            r["exact"] += int(predicted == actual)
            r["gold"] += len(actual)
            r["predicted"] += len(predicted)
            for key, project in [
                ("model", lambda v: (v[0], v[1])),
                ("description", lambda v: (v[0], v[2])),
                ("pair", lambda v: v),
            ]:
                # Multiset intersection penalizes missed, duplicate and extra items.
                r[key] += (Counter(map(project, actual)) & Counter(map(project, predicted))).total()
    return results


def metrics(r):
    def score(key):
        hit = r[key]
        return dict(
            correct=hit,
            precision=hit / max(r["predicted"], 1),
            recall=hit / r["gold"],
            f1=2 * hit / (r["gold"] + r["predicted"]),
        )

    return dict(
        invoices=r["invoices"],
        pages=r["pages"],
        expected_items=r["gold"],
        predicted_items=r["predicted"],
        flagged_for_review=r["flagged"],
        exact_invoices=r["exact"],
        exact_rate=r["exact"] / r["invoices"],
        model_number=score("model"),
        description=score("description"),
        pair=score("pair"),
    )


def save(path, record, compact=False):
    payload = json.dumps(
        record,
        indent=None if compact else 2,
        separators=(",", ":") if compact else None,
        allow_nan=False,
    )
    tmp = path.with_suffix(".tmp")
    tmp.write_text(payload + "\n", encoding="utf-8", newline="\n")
    tmp.replace(path)


def train(args):
    data = Dataset(args.dataset)
    try:
        groups, fields = load_index(data)
        print("Documents:", {k: len(v) for k, v in groups.items()}, flush=True)
        model, counts = fit(data, groups["train"], fields, args.workers)
        print("Choosing threshold on validation invoices", flush=True)
        choices = evaluate(
            data, groups["validation"], model, args.workers, [0.4, 0.5, 0.6, 0.7, 0.8]
        )

        def rank(t):
            m = metrics(choices[t])
            return m["pair"]["f1"], m["exact_rate"], -m["flagged_for_review"], t

        best = max(choices, key=rank)
        model["threshold"] = best
        args.output.mkdir(parents=True, exist_ok=True)
        destination = args.output / "model.json"
        save(destination, model, compact=True)
        report = dict(
            training=dict(
                invoices=len(groups["train"]),
                spans=counts,
                items=sum(len(d["items"]) for d in groups["train"]),
            ),
            model_sha256=hashlib.sha256(destination.read_bytes()).hexdigest(),
            threshold=best,
            validation=metrics(choices[best]),
        )
        print("Validation:", json.dumps(report["validation"]), flush=True)
        if not args.validation_only:
            # Only the frozen, reloaded model is tested.
            final = extractor.load_model(destination)
            result = evaluate(data, groups["test"], final, args.workers, [final["threshold"]])
            report["test"] = metrics(result[best])
            print("Test:", json.dumps(report["test"]), flush=True)
        save(args.output / "metrics.json", report)
        print(f"Saved {destination}", flush=True)
    finally:
        data.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset", type=Path, help="Path to the original ZIP or extracted root")
    parser.add_argument("--output", type=Path, default=ROOT / ".models" / "invoice-items")
    parser.add_argument("--workers", type=int, default=4, choices=range(1, 17))
    parser.add_argument(
        "--validation-only",
        action="store_true",
        help="Leave the test partition untouched during development",
    )
    train(parser.parse_args())
