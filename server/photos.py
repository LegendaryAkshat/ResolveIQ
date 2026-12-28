"""Keep up to three normalized JPEG views in the existing versioned photo slot."""

from hashlib import sha256
from io import BytesIO
from zipfile import ZIP_STORED, ZipFile

from .models import Photo

MAX_VIEWS = 3


def bundle(images: list[bytes]) -> bytes | None:
    if not images:
        return None
    if len(images) > MAX_VIEWS:
        raise ValueError("Choose up to three product photos.")
    if len(set(images)) != len(images):
        raise ValueError("Choose distinct views. The same photo was attached twice.")
    if len(images) == 1:
        return images[0]
    stream = BytesIO()
    with ZipFile(stream, "w", compression=ZIP_STORED) as archive:
        for i, image in enumerate(images):
            archive.writestr(f"{i}.jpg", image)
    return stream.getvalue()


def views(raw: bytes | None) -> list[bytes]:
    # Only the server creates archives. Uploaded files pass through clean_image first.
    if not raw:
        return []
    if not raw.startswith(b"PK\x03\x04"):
        return [raw]
    with ZipFile(BytesIO(raw)) as archive:
        return [archive.read(name) for name in archive.namelist()]


def fingerprints(raw: bytes | None) -> list[str]:
    return [sha256(image).hexdigest() for image in views(raw)]


def combine(results: list[Photo]) -> Photo:
    """A majority cannot overrule a contradictory or unverifiable view."""
    if not results:
        return Photo()
    if len(results) == 1:
        return results[0]
    labels = {p.signal for p in results if p.signal not in {None, "uncertain"}}
    if any(p.comparison == "mismatch" for p in results):
        reason = "At least one view appears to show a different product. Check each view."
        return Photo(
            result="unclear", comparison="mismatch", conflict=reason, detail=reason, views=results
        )
    if len(labels) > 1:
        reason = "The views suggest different defects or conditions. A reviewer must compare them."
        return Photo(result="unclear", conflict=reason, detail=reason, views=results)
    if any(p.result == "unavailable" for p in results):
        return Photo(
            result="unavailable",
            detail="A view could not be analysed. Review all photos manually.",
            views=results,
        )
    if not all(
        p.result == "damage"
        and p.comparison == "similar"
        and p.signal in {"break", "scratch", "dent"}
        and (p.score or 0) >= 0.75
        for p in results
    ):
        return Photo(
            result="unclear",
            detail="At least one view lacks clear, matching damage evidence. Request a sharper view.",
            views=results,
        )
    weakest = min(results, key=lambda p: p.score or 0)
    return weakest.model_copy(
        update={"views": results, "detail": f"All {len(results)} views agree. {weakest.detail}"}
    )
