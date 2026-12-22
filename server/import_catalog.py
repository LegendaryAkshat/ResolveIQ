"""Build a private catalog from reviewed photos and a UTF-8 CSV."""

import argparse
import csv
import hashlib
import json
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageOps

from .catalog import CATALOG
from .product_index import DEFAULT_DIR, ProductRecord


def preview(path: Path) -> bytes:
    with Image.open(path, formats=["JPEG", "PNG", "WEBP"]) as source:
        source.thumbnail((720, 720))
        image = ImageOps.exif_transpose(source).convert("RGBA")
        background = Image.new("RGB", image.size, "white")
        background.paste(image, mask=image.getchannel("A"))
        output = BytesIO()
        background.save(output, "JPEG", quality=90)
        return output.getvalue()


def import_catalog(manifest: Path, photos: Path, output: Path) -> int:
    images = output / "images"
    images.mkdir(parents=True, exist_ok=True)
    products: dict[str, ProductRecord] = {}
    with manifest.open(encoding="utf-8-sig", newline="") as source:
        reader = csv.DictReader(source)
        if not {"sku", "name", "upc", "photo"}.issubset(reader.fieldnames or ()):
            raise ValueError("Expected sku, name, upc and photo columns.")
        for row in reader:
            product = ProductRecord(
                sku=row["sku"].strip().upper(), name=row["name"].strip(), upc=row["upc"].strip()
            )
            saved = products.setdefault(product.sku, product)
            if product.sku in CATALOG or (saved.name, saved.upc) != (product.name, product.upc):
                raise ValueError(f"Conflicting product on line {reader.line_num}")
            filename = row["photo"].strip()
            if not filename:
                continue
            path = photos / filename
            if path.name != filename or path.is_symlink() or not path.is_file():
                raise ValueError(f"Expected a photo filename on line {reader.line_num}")
            data = preview(path)
            key = hashlib.sha256(data).hexdigest()
            if key not in saved.images:
                (images / f"{key}.jpg").write_bytes(data)
                saved.images.append(key)
    if not products:
        raise ValueError("The product list is empty.")
    # Publish only a complete manifest. Failed imports leave the prior index intact.
    temporary = output / "products.json.tmp"
    records = [p.model_dump() for p in products.values()]
    temporary.write_text(json.dumps(records, ensure_ascii=False, indent=2), encoding="utf8")
    temporary.replace(output / "products.json")
    return len(products)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("photos", type=Path)
    parser.add_argument("--output", type=Path, default=DEFAULT_DIR)
    args = parser.parse_args()
    count = import_catalog(args.manifest, args.photos, args.output)
    print(f"Indexed {count} products. Restart the server to load the updated catalog.")


if __name__ == "__main__":
    main()
