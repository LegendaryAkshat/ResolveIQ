"""Fetch the pinned model assets once. Inference never downloads anything."""

import hashlib
from pathlib import Path
from urllib.request import urlopen

MODEL_DIR = Path(__file__).resolve().parents[1] / ".models"
CLIP = "https://huggingface.co/Xenova/clip-vit-base-patch32/resolve/6b7c523703ae26e39be4b03774966f8571c7f523"
MINILM = "https://huggingface.co/Xenova/all-MiniLM-L6-v2/resolve/751bff37182d3f1213fa05d7196b954e230abad9"
FILES = [
    (CLIP, "tokenizer.json", "f7f3b7af117d467b58374797691a6438d3e6b9e9cef800dfd5dced7f697a90cd"),
    (
        CLIP,
        "onnx/model_quantized.onnx",
        "0898a3facfdb27f0a041e57649b4989cfd094e4a0040d6ae75ed69917dfc7328",
    ),
    (MINILM, "tokenizer.json", "da0e79933b9ed51798a3ae27893d3c5fa4a201126cef75586296df9b4d2c62a0"),
    (
        MINILM,
        "onnx/model_quantized.onnx",
        "afdb6f1a0e45b715d0bb9b11772f032c399babd23bfc31fed1c170afc848bdb1",
    ),
]


def download() -> None:
    for base, filename, checksum in FILES:
        directory = MODEL_DIR / "minilm" if base == MINILM else MODEL_DIR
        directory.mkdir(exist_ok=True, parents=True)
        target = directory / Path(filename).name
        if target.exists() and hashlib.sha256(target.read_bytes()).hexdigest() == checksum:
            continue
        print(f"Downloading {filename} ...", flush=True)
        temp = target.with_suffix(".partial")
        digest = hashlib.sha256()
        with (
            urlopen(f"{base}/{filename}?download=true", timeout=120) as response,
            temp.open("wb") as file,
        ):
            while chunk := response.read(1024 * 1024):
                file.write(chunk)
                digest.update(chunk)
        if digest.hexdigest() != checksum:
            raise ValueError(f"Checksum mismatch for {filename}. Try downloading again.")
        temp.replace(target)
    print("Local photo analysis and guide retrieval are ready.")


if __name__ == "__main__":
    download()
