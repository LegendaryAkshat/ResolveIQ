"""Build the public image encoder and reference vectors from the pinned CLIP weights."""

import json
import shutil
import sys
from dataclasses import asdict
from pathlib import Path

import numpy as np
import onnx

from . import vision
from .catalog import POLICIES, PRODUCTS, SUBSTITUTES


def export(directory: Path) -> None:
    public = directory / "public"
    public.mkdir(parents=True, exist_ok=True)
    if not vision.ready():
        raise RuntimeError("Run python -m server.download first.")
    # Fixed prompts can be encoded once, leaving only the image graph on the device.
    onnx.utils.extract_model(
        str(vision.WEIGHTS),
        str(public / "clip-vision-q8.onnx"),
        ["pixel_values"],
        ["image_embeds"],
        infer_shapes=False,
    )
    session, ids, mask = vision.load_model()
    (text,) = session.run(
        ["text_embeds"],
        {
            "input_ids": ids,
            "attention_mask": mask,
            "pixel_values": np.zeros((1, 3, 224, 224), dtype=np.float32),
        },
    )
    references = {}
    for product in PRODUCTS:
        path = vision.PUBLIC / "products" / (product.image + ".webp")
        shutil.copyfile(path, public / path.name)
        references[product.image] = vision.reference_vector(path).tolist()
    weights, bias = vision.load_defect_model()
    model = {
        "bytes": (public / "clip-vision-q8.onnx").stat().st_size,
        "references": references,
        "prompts": dict(zip(vision.PROMPTS, text.tolist(), strict=True)),
        "classes": vision.CLASSES,
        "weights": weights.T.tolist(),
        "bias": bias.tolist(),
    }
    (public / "vision.json").write_text(json.dumps(model), encoding="utf-8")
    catalog = {
        "products": [asdict(p) for p in PRODUCTS],
        "policies": [asdict(p) for p in POLICIES],
        "substitutes": [asdict(s) for s in SUBSTITUTES],
    }
    (directory / "catalog.json").write_text(json.dumps(catalog), encoding="utf-8")


if __name__ == "__main__":
    export(Path(sys.argv[1]))
