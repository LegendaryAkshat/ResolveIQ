"""Local CLIP triage. Only reference vectors are cached, never customer uploads."""

import logging
import math
from collections.abc import Callable
from functools import cache, lru_cache
from io import BytesIO
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps

from . import surfaces
from .catalog import CATALOG
from .download import MODEL_DIR
from .models import Photo
from .product_index import catalog
from .runtime import memory_slot

WEIGHTS = MODEL_DIR / "model_quantized.onnx"
DEFECT_MODEL = Path(__file__).parent / "assets" / "defects.npz"
CLASSES = ("break", "dent", "scratch", "intact")
TOKENIZER = MODEL_DIR / "tokenizer.json"
PUBLIC = Path(__file__).resolve().parents[1] / "web/public"
# Separate the kind of evidence from the product category. A close-up of
# hardware should not have to look like a full chair to be useful.
EVIDENCE = {
    "crack": "a close up photo of a broken piece of furniture with a crack or split",
    "snapped": "a photograph showing a snapped off piece of broken furniture lying on the floor, splinters",
    "scratch": "a close up photo of scratches and scuff marks on wooden furniture",
    "dent": "a close up photo of a dent or impact indentation in wooden furniture",
    "empty": "a photo of an empty clear plastic bag for missing screws",
    "hardware": "a photo of metal bolts, screws and washers for assembly",
    "intact": "a photo of undamaged furniture in good condition",
    "unrelated": "a photo of an unrelated object such as clothing, shoes, a person, paper or landscape",
}
CATEGORIES = {
    "chair": "a dining chair",
    "desk": "a writing desk",
    "sofa": "a sofa",
    "shelf": "a bookshelf",
    "cabinet": "a sideboard cabinet",
    "lounge": "an armchair",
    "table": "a dining table",
}
COMPONENT_VIEWS = {
    "chair": (
        "a photo of a wooden chair with a snapped off leg lying on the floor",
        "a photo of a wooden chair with its legs on the floor",
    ),
    "shelf": (
        "a bookshelf with a broken shelf split into two jagged pieces",
        "a bookshelf with intact shelves",
    ),
}
PROMPTS = {
    **EVIDENCE,
    **CATEGORIES,
    **{f"broken_{key}": pair[0] for key, pair in COMPONENT_VIEWS.items()},
    **{f"intact_{key}": pair[1] for key, pair in COMPONENT_VIEWS.items()},
}


def ready() -> bool:
    return TOKENIZER.is_file() and WEIGHTS.is_file() and WEIGHTS.stat().st_size == 153695702


@cache
def load_model():
    import onnxruntime as ort
    from tokenizers import Tokenizer

    options = ort.SessionOptions()
    options.intra_op_num_threads = 2
    session = ort.InferenceSession(str(WEIGHTS), options, providers=["CPUExecutionProvider"])
    tokenizer = Tokenizer.from_file(str(TOKENIZER))
    tokenizer.enable_padding(pad_id=49407)
    entries = tokenizer.encode_batch(list(PROMPTS.values()))
    ids = np.array([item.ids for item in entries], dtype=np.int64)
    mask = np.array([item.attention_mask for item in entries], dtype=np.int64)
    return session, ids, mask


def encode(image: Image.Image) -> tuple[dict[str, float], np.ndarray]:
    session, ids, mask = load_model()
    crop = ImageOps.fit(image.convert("RGB"), (224, 224), Image.Resampling.BICUBIC)
    pixels = np.array(crop, dtype=np.float32) / 255
    pixels = (pixels - [0.48145466, 0.4578275, 0.40821073]) / [0.26862954, 0.26130258, 0.27577711]
    inputs = {
        "input_ids": ids,
        "attention_mask": mask,
        "pixel_values": pixels.transpose(2, 0, 1)[None].astype("float32"),
    }
    logits, vectors = session.run(["logits_per_image", "image_embeds"], inputs)
    return dict(zip(PROMPTS, logits[0].tolist(), strict=True)), vectors[0]


@lru_cache(maxsize=256)
def reference_vector(path: Path) -> np.ndarray:
    with Image.open(path) as image:
        return encode(image)[1]


def compare(vector: np.ndarray, sku: str | None, photo: Photo, logits: dict[str, float]) -> None:
    demo = CATALOG.get(sku) if sku else None
    if demo:
        category = demo.image
        name = demo.image + ".webp"
        references = [("/products/" + name, PUBLIC / "products" / name)]
    elif sku and (product := catalog().products.get(sku)):
        category = next((key for key in CATEGORIES if key in product.name.lower().split()), None)
        references = [
            ("/api/catalog/images/" + key, catalog().photos[key]) for key in product.images
        ]
    else:
        category = None
        references = []

    for url, path in references:
        if path.is_symlink() or not path.is_file():
            continue
        try:
            similarity = float(vector @ reference_vector(path))
        except OSError:
            logging.warning("Skipping unreadable catalog view %s", path.name)
            continue
        photo.compared += 1
        if photo.similarity is None or similarity > photo.similarity:
            photo.similarity, photo.reference = similarity, url

    def alternate_reference(key):
        # Compare only within the public catalog, never across merchants.
        if not demo:
            return None
        path = PUBLIC / "products" / (key + ".webp")
        if path.is_symlink() or not path.is_file():
            return None
        try:
            return float(vector @ reference_vector(path))
        except OSError:
            return None

    compare_scores(category, photo, logits, alternate_reference)
    # Merchant views often include other furniture or a dimension graphic.
    # A category prompt alone cannot contradict a similar SKU-specific photo.
    if (
        not demo
        and photo.comparison == "mismatch"
        and photo.similarity is not None
        and photo.similarity >= 0.72
    ):
        photo.comparison = "uncertain"
        if photo.signal == "unrelated":
            photo.signal = "uncertain"
        photo.detail = "Catalog and category signals disagree. Ask for a full view and model label."


def compare_scores(
    category: str | None,
    photo: Photo,
    logits: dict[str, float],
    alternate_reference: Callable[[str], float | None],
) -> None:
    if photo.similarity is not None:
        photo.similarity = round(min(photo.similarity, 1.0), 4)
    if photo.signal == "unrelated":
        photo.comparison = "mismatch"
        return
    if photo.similarity is None:
        return

    # Low similarity can mean a new angle or a close-up. Require positive
    # evidence of a competing category before flagging the wrong product.
    photo.comparison = "uncertain"
    if photo.signal in ("hardware", "missing_hardware"):
        return
    if category and photo.similarity < 0.95:
        best, second = sorted(CATEGORIES, key=logits.get, reverse=True)[:2]
        strength = logits[best]
        gap = strength - logits[category]
        # A narrow prompt lead needs support from the actual catalog image.
        # Surface damage is often too close to distinguish furniture types.
        corroborated = False
        plausible = strength >= 26 and gap >= 2 and strength - logits[second] >= 2
        related = {category, best} in ({"chair", "lounge"}, {"desk", "table"})
        strong = strength >= 27 and gap >= 2.5
        if plausible and (related or (not strong and photo.signal == "intact")):
            alternative = alternate_reference(best)
            if alternative is not None:
                lead = alternative - photo.similarity
                corroborated = (alternative >= 0.88 and lead >= 0.05) or (
                    gap >= 2.5 and alternative >= 0.78 and lead >= 0.10
                )
        # Desks can look like tables and lounge chairs like dining chairs.
        # Require the competing catalog photo to support the text prompt.
        if related and not corroborated:
            return
        if strong or corroborated:
            # A tabletop, seat and drawer can look alike in a surface detail,
            # even when the defect classifier thinks the finish is intact.
            if strength <= max(logits["scratch"], logits["dent"]):
                return
            photo.comparison = "mismatch"
            # Two competing categories can both contradict the claim.
            if strength - logits[second] < 1.5:
                reason = (
                    f"The photo appears to show a different product than {CATEGORIES[category]}."
                )
            else:
                reason = (
                    f"The photo looks more like {CATEGORIES[best]} than {CATEGORIES[category]}."
                )
            if photo.signal in ("break", "scratch", "dent"):
                reason = f"{photo.detail} {reason}"
            photo.detail = reason + " Check the model and ask for a full product view."
            return
    if photo.similarity >= 0.72:
        photo.comparison = "similar"


def empty_bay(image: Image.Image) -> bool:
    """Look for one light, low-contrast gap alongside three dark bolts in a four-bay tray."""
    gray = np.asarray(image.convert("L").resize((160, 160)))[45:120]
    slots = [slot[:, 5:-5] for slot in np.split(gray, 4, axis=1)]
    return vacant_slot(
        [(float(slot.std()), float(slot.mean()), float(slot.mean(axis=0).std())) for slot in slots]
    )


def vacant_slot(slots: list[tuple[float, float, float]]) -> bool:
    # A bolt shaft runs down the tray. Its contrast survives averaging pixels
    # down each column, unlike scattered fasteners on a light background.
    if len(slots) != 4 or any(len(slot) != 3 for slot in slots):
        return False
    occupied = sum(
        deviation > 32 and column_contrast >= 0.6 * deviation
        for deviation, _, column_contrast in slots
    )
    empty = sum(deviation < 28 and mean > 160 for deviation, mean, _ in slots)
    return occupied == 3 and empty == 1


def detail_view(image: Image.Image) -> tuple[dict[str, float], np.ndarray]:
    x, y = image.width // 5, image.height // 5
    return encode(image.crop((x, y, image.width - x, image.height - y)))


def defect_features(image: Image.Image, vector: np.ndarray) -> np.ndarray:
    """Retain the whole-scene context while magnifying surface marks."""
    _, close_up = detail_view(image)
    return (vector + close_up) / 2


@cache
def load_defect_model() -> tuple[np.ndarray, np.ndarray]:
    with np.load(DEFECT_MODEL, allow_pickle=False) as model:
        if tuple(model["classes"]) != CLASSES:
            raise ValueError("Unexpected defect model classes")
        return model["weights"], model["bias"]


def predict_defect(vector: np.ndarray) -> tuple[str, float]:
    weights, bias = load_defect_model()
    scores = vector @ weights + bias
    second, first = np.argsort(scores)[-2:]
    return CLASSES[first], float(scores[first] - scores[second])


def classify(
    image: Image.Image, vector: np.ndarray, logits: dict[str, float], sku: str | None = None
) -> Photo:
    # Reuse the same close-up across both classifiers.
    @cache
    def crop():
        return detail_view(image)

    def predict(view):
        if view == "lower":
            side = round(min(image.size) * 0.8)
            left = (image.width - side) // 2
            lower = image.crop((left, image.height - side, left + side, image.height))
            return predict_defect(encode(lower)[1])
        if view == "scene":
            return predict_defect(vector)
        detail = crop()[1]
        return predict_defect(detail if view == "detail" else (vector + detail) / 2)

    photo = classify_scores(
        logits,
        rank_prompts(logits),
        predict,
        lambda: empty_bay(image),
        lambda: crop()[0]["hardware"] - crop()[0]["empty"],
    )
    compare(vector, sku, photo, logits)
    surfaces.review(photo, logits, surfaces.measure(vector, crop()[1]))
    return photo


def rank_prompts(logits: dict[str, float]) -> tuple[str, str, float, float]:
    values = {key: logits[key] for key in EVIDENCE}
    values["break"] = max(values.pop("crack"), values.pop("snapped"))
    # A wide view can hide a break from the close-up prompts. Compare both
    # conditions of the same furniture so its shape alone cannot imply damage.
    category = max(CATEGORIES, key=logits.get)
    if category in COMPONENT_VIEWS and logits[category] >= 27:
        broken = logits[f"broken_{category}"]
        intact = logits[f"intact_{category}"]
        if broken > values["break"] and broken > intact:
            values["break"] = broken
            values["intact"] = max(values["intact"], intact)
    # The two close-up prompts also fire on intact wood grain. Apply offsets
    # chosen on the development images, then group defects before softmax.
    values["dent"] -= 1.5
    values["scratch"] -= 0.8
    defects = {k: values.pop(k) for k in ("break", "dent", "scratch")}
    subtype = max(defects, key=defects.get)
    values[subtype] = defects[subtype]
    winner = max(values, key=values.get)
    total = sum(math.exp(value - values[winner]) for value in values.values())
    gap = defects[subtype] - sorted(defects.values())[-2]
    return category, winner, round(1 / total, 4), gap


def review_tie(signal: str, predict: Callable[[str], tuple[str, float]]) -> tuple[str, str]:
    """Suggest a surface label for review without strengthening the evidence."""
    _, scene_gap = predict("scene")
    detail, detail_gap = predict("detail")
    # The wider scene can wash out a small mark. Require the joint prediction
    # to agree with the close-up and no clear competing signal in the scene.
    if (
        signal == detail
        and detail in {"scratch", "dent"}
        and detail_gap >= 0.10
        and scene_gap < 0.10
    ):
        return detail, f"Possible {detail} in the close-up. Request another angle to confirm."
    return "uncertain", "Two visual labels are nearly tied. Request another angle."


def classify_scores(
    logits: dict[str, float],
    ranking: tuple[str, str, float, float],
    predict: Callable[[str], tuple[str, float]],
    empty: Callable[[], bool],
    hardware_gap: Callable[[], float],
) -> Photo:
    """Share thresholds across runtimes. Defer the second image pass until needed."""
    category, winner, score, prompt_gap = ranking
    photo = Photo(
        result="unclear",
        signal="missing_hardware" if winner == "empty" else winner,
        score=score,
        detail="The photo is inconclusive.",
    )
    # A shiny drawer pull can dominate the hardware prompt even when the
    # damage is beside it. Require both views to agree before suggesting a
    # surface defect for review. Never override a vacant slot.
    vacant = winner == "hardware" and empty()
    if winner == "hardware" and score < 0.75 and not vacant:
        signal, margin = predict("combined")
        if (
            signal in {"dent", "scratch"}
            and logits["hardware"] - logits[signal] <= 1.5
            and margin >= 0.20
        ):
            scene, scene_gap = predict("scene")
            detail, detail_gap = predict("detail")
            if scene == detail == signal and min(scene_gap, detail_gap) >= 0.20:
                photo.signal = signal
                photo.class_margin = round(margin, 4)
                photo.detail = (
                    f"Possible {signal} near a fitting. Check the surface and hardware separately."
                )
                return photo

    weak_hardware = (
        winner in ("empty", "hardware")
        and not vacant
        and score < 0.50
        and logits[category] > logits[winner]
    )
    if winner in ("empty", "hardware", "unrelated") and not weak_hardware:
        if score < 0.50:
            photo.signal = "uncertain"
        elif winner == "unrelated":
            photo.detail = "The image appears unrelated to furniture."
        elif (
            winner == "empty"
            and logits["empty"] - logits["hardware"] <= 1.0
            and hardware_gap() >= 2.5
            and not empty()
        ):
            # A clear bag can resemble an empty packet even when the center
            # contains metal fasteners. Never infer quantity from visibility.
            photo.signal = "hardware"
            photo.detail = (
                "Hardware visible in the close-up. Verify the count against the parts list."
            )
        elif winner == "empty" or vacant:
            photo.signal = "missing_hardware"
            photo.detail = "Possible empty packet or vacant bolt slot. Verify the contents against the parts list."
        else:
            photo.detail = "Hardware is visible. Verify the part count against the assembly guide."
        return photo

    if winner == "intact" and logits["intact"] < 21 and max(logits[key] for key in CATEGORIES) < 23:
        photo.signal = "unrelated"
        photo.detail = "No clear furniture category. Ask for a wider view of the product."
        return photo

    # The fitted classifier can suggest a different label, but never promote
    # a disagreement to strong evidence for a replacement.
    signal, margin = predict("combined")
    photo.prompt_signal = None if weak_hardware else winner
    photo.class_margin = round(margin, 4)
    if weak_hardware and (signal == "intact" or margin < 0.20):
        photo.signal = "uncertain"
        return photo
    # The center can miss a leg or a fallen fragment. For contradictory views
    # of a seat, check the lower edge before suggesting a break for review.
    if (
        margin < 0.20
        and signal in {"intact", "break"}
        and category in {"chair", "lounge"}
        and predict("scene")[0] == "break"
        and predict("detail")[0] == "intact"
    ):
        lower, gap = predict("lower")
        if lower == "break" and gap >= 0.10:
            photo.signal = "break"
            photo.detail = (
                "Possible break near the base. Verify the component and any loose pieces."
            )
            return photo
    if margin < 0.05:
        photo.signal, photo.detail = review_tie(signal, predict)
        return photo

    photo.signal = signal
    if signal == "intact":
        photo.detail = "No clear defect visible. A close-up may help."
    else:
        label = {
            "break": "crack or broken component",
            "scratch": "scratch or scuff",
            "dent": "dent or indentation",
        }[signal]
        photo.detail = f"Possible {label}. Verify the location and cause."
        if signal == winner and score >= 0.75 and prompt_gap >= 0.5 and margin >= 0.20:
            photo.result = "damage"
    if signal != winner:
        photo.detail += " The image classifier and text prompts disagree."
    return photo


@memory_slot(load_model.cache_clear)
def inspect_photo(raw: bytes | None, sku: str | None = None) -> Photo:
    from .photos import combine, views

    # On the free instance reuse one model session across angles of the same claim.
    return combine([inspect_view(image, sku) for image in views(raw)])


def confirm_damage(photo: Photo, sku: str | None) -> Photo:
    if sku and photo.comparison != "similar":
        photo.result = "unclear"
        if photo.comparison == "uncertain":
            photo.detail += " The view cannot confirm the product."
        elif photo.comparison == "unavailable":
            photo.detail += " No catalog view available."
    elif photo.result == "unclear" and photo.signal in ("break", "scratch", "dent"):
        photo.detail += " Weak or conflicting visual signals."
    return photo


def inspect_view(raw: bytes, sku: str | None) -> Photo:
    if not raw:
        return Photo()
    if ready():
        try:
            with Image.open(BytesIO(raw)) as image:
                if np.asarray(image.convert("L").resize((64, 64))).std() < 5:
                    return Photo(
                        result="unclear",
                        signal="uncertain",
                        detail="Too little contrast. Request a clearer photo.",
                    )
                gray = np.asarray(image.convert("L").resize((256, 256)), dtype=np.float32)
                if max(np.max(np.abs(np.diff(gray, axis=i))) for i in (0, 1)) < 9:
                    return Photo(
                        result="unclear",
                        signal="uncertain",
                        detail="Edges are too soft to verify damage. Request a focused close-up.",
                    )
                logits, vector = encode(image)
                photo = classify(image, vector, logits, sku)
            return confirm_damage(photo, sku)
        except Exception:
            logging.exception("Photo inference failed")
    return Photo(
        result="unavailable", detail="Local model unavailable. Inspect the photo manually."
    )
