"""Build the public image encoder and reference vectors from the pinned CLIP weights."""

import gzip
import hashlib
import json
import shutil
import sys
import zlib
from dataclasses import asdict
from pathlib import Path

import numpy as np
import onnx

from . import surfaces, vision
from .browser_rules import ROOT, export_rules
from .catalog import POLICIES, PRODUCTS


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
    weights_path = public / "clip-vision-q8.onnx"
    raw = weights_path.read_bytes()
    # Short matches in quantized weights cost more than encoding them directly.
    # Z_FILTERED skips those matches while retaining standard gzip decoding.
    encoder = zlib.compressobj(level=6, wbits=31, memLevel=9, strategy=zlib.Z_FILTERED)
    compressed = encoder.compress(raw) + encoder.flush()
    if gzip.decompress(compressed) != raw:
        raise RuntimeError("Photo model changed while packing the browser build.")
    digest = hashlib.sha256(raw).hexdigest()
    filename = f"clip-{digest[:16]}.bin"
    (public / filename).write_bytes(compressed)
    weights_path.unlink()
    surface_weights, surface_bias, packaging = surfaces.parameters()
    model = {
        "surface": {
            "weights": surface_weights.tolist(),
            "bias": surface_bias.tolist(),
            "classes": surfaces.TYPES,
            "packaging": packaging.tolist(),
        },
        "bytes": len(raw),
        "file": filename,
        "sha256": digest,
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
        "merchants": json.loads((ROOT / "tests/fixtures/catalog/products.json").read_text()),
    }
    (directory / "catalog.json").write_text(json.dumps(catalog), encoding="utf-8")
    export_rules(directory)


if __name__ == "__main__":
    export(Path(sys.argv[1]))
