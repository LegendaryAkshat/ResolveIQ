"""Fetch the two pinned CLIP assets once. Inference never downloads anything."""

import hashlib
from pathlib import Path
from urllib.request import urlopen

MODEL_DIR = Path(__file__).resolve().parents[1] / ".models"
REVISION = "6b7c523703ae26e39be4b03774966f8571c7f523"
BASE = f"https://huggingface.co/Xenova/clip-vit-base-patch32/resolve/{REVISION}"
FILES = {
    "tokenizer.json": "f7f3b7af117d467b58374797691a6438d3e6b9e9cef800dfd5dced7f697a90cd",
    "onnx/model_quantized.onnx": "0898a3facfdb27f0a041e57649b4989cfd094e4a0040d6ae75ed69917dfc7328",
}


def download() -> None:
    MODEL_DIR.mkdir(exist_ok=True)
    for filename, checksum in FILES.items():
        target = MODEL_DIR / Path(filename).name
        if target.exists() and hashlib.sha256(target.read_bytes()).hexdigest() == checksum:
            continue
        print(f"Downloading {filename} ...", flush=True)
        temp = target.with_suffix(".partial")
        digest = hashlib.sha256()
        with urlopen(f"{BASE}/{filename}", timeout=120) as response, temp.open("wb") as file:
            while chunk := response.read(1024 * 1024):
                file.write(chunk)
                digest.update(chunk)
        if digest.hexdigest() != checksum:
            raise ValueError(f"Checksum mismatch for {filename}. Try downloading again.")
        temp.replace(target)
    print("Local photo analysis is ready.")


if __name__ == "__main__":
    download()
