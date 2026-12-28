"""Prepare only the fictional walkthroughs for the public, static demo."""

import json
import sys
from pathlib import Path
from typing import get_args

from fastapi.encoders import jsonable_encoder

from . import demo


def export(directory: Path) -> None:
    public = directory / "public"
    public.mkdir(parents=True, exist_ok=True)
    samples = {}
    for scenario in get_args(demo.Scenario):
        sample = demo.walkthrough(scenario)
        if scenario != "no-photo" and sample["photo"].signal != "break":
            raise RuntimeError("Download the photo models before building the public demo.")
        samples[scenario] = jsonable_encoder(sample)
        (public / f"{scenario}.pdf").write_bytes(demo.pdf(scenario))
    (directory / "samples.json").write_text(json.dumps(samples), encoding="utf-8")


if __name__ == "__main__":
    export(Path(sys.argv[1]))
