"""Public walkthroughs use fixed fictional inputs. No workspace or user data enters here."""

from datetime import UTC, datetime
from functools import lru_cache
from pathlib import Path
from threading import Lock
from time import perf_counter
from typing import Literal

from . import assistant, communication, report, vision
from .catalog import CATALOG, COMPATIBLE, DAMAGE, PROOF, REVIEW, STOCK, service_stock
from .investigation import investigate
from .invoice import read_invoice
from .models import Claim, ComposeRequest, Photo

Scenario = Literal["repair", "conflict", "shortage", "no-photo"]
SPLIT = Path(__file__).resolve().parents[1] / "web/public/products/split.webp"
REPORTED = datetime(2026, 12, 28, 9, tzinfo=UTC)
_lock = Lock()


def pdf(scenario: Scenario) -> bytes:
    with _lock:
        return _pdf(scenario)


@lru_cache(maxsize=4)
def _pdf(scenario: Scenario) -> bytes:
    data = _run(scenario)
    case = {
        **data,
        "product": data["sku"],
        "created": REPORTED.isoformat(),
        "status": "Simulated review",
        "finding": data["finding"].model_dump(),
        "photo": data["photo"].model_dump(),
        "events": [],
    }
    return report.render(
        case, None if scenario == "no-photo" else SPLIT.read_bytes(), [], sample=True
    )


def walkthrough(scenario: Scenario) -> dict:
    # Only one cold inference per scenario, even if several judges open it together.
    with _lock:
        return _run(scenario)


@lru_cache(maxsize=1)
def _sample_photo(inspect):
    # Same immutable chair, SKU and photo across the three pictured scenarios.
    return inspect(SPLIT.read_bytes(), "AAR-01")


@lru_cache(maxsize=4)
def _run(scenario: Scenario) -> dict:
    start = perf_counter()
    product = CATALOG["AAR-01"]
    leg = next(p for p in product.parts if p.sku == "AAR-FL-01")
    claim = Claim(
        customer="Asha Rao",
        product=product.sku,
        order="ORD-84167",
        complaint="The front left leg of my dining chair arrived with a deep crack.",
    )
    order = "ORD-84176" if scenario == "conflict" else claim.order
    receipt = f"Order ID: {order}\nSKU: {product.sku}\nDate: 2026-12-05"
    bill, _, _ = read_invoice(receipt.encode(), "sample.txt")
    stock = service_stock()
    if scenario == "shortage":
        stock[leg.sku] = 0
    photo = Photo()
    started_photo = perf_counter()
    hits = _sample_photo.cache_info().hits
    if scenario != "no-photo":
        photo = _sample_photo(vision.inspect_photo)
        if photo.result == "unavailable":
            # This specific sample has a known label. Never infer a pass for a user upload.
            photo = Photo(
                result="damage", detail="Labeled sample crack. Live photo model unavailable."
            )
    photo_ms = round((perf_counter() - started_photo) * 1000, 3)
    finding = investigate(
        claim, bill, photo, REPORTED.date(), stock, local_only=True, record_times=True
    )
    if scenario != "no-photo":
        finding.report.timings_ms[
            "Photo" if _sample_photo.cache_info().hits == hits else "Saved photo lookup"
        ] = photo_ms
    elapsed = round((perf_counter() - start) * 1000, 1)
    status = {"replace": "In review", "request": "Needs info", "refer": "Escalated"}[
        finding.outcome
    ]
    case = {
        **claim.model_dump(),
        "created": REPORTED.isoformat(),
        "status": status,
        "version": 1,
        "events": [],
        "finding": finding.model_dump(),
        "photo": photo.model_dump(),
    }
    substitute = next((o for o in finding.options if o.kind == "substitute"), None)
    prompts = [
        "Why this decision?",
        "Which policy applies?",
        "What is in stock?",
        "What should I do next?",
    ]
    answers = [assistant.answer(1, case, q, stock, REPORTED) | {"question": q} for q in prompts]
    drafts = {}
    states = {"review": case}
    if substitute:
        states["manager"] = case | {
            "status": "Manager review",
            "proposal": {"option": substitute.model_dump()},
        }
        states["approved"] = case | {"status": "Approved", "fulfillment": substitute.model_dump()}
    elif finding.outcome == "replace":
        states["approved"] = case | {"status": "Approved"}
    for stage, sample in states.items():
        drafts[stage] = communication.compose(
            sample, ComposeRequest(version=1, channel="Chat"), stock, REPORTED
        )["text"]
    return {
        "order": claim.order,
        "customer": claim.customer,
        "complaint": claim.complaint,
        "product": product.name,
        "sku": product.sku,
        "reported": REPORTED.date(),
        "invoice": {"order": bill.order, "product": bill.product, "purchased": bill.purchased},
        "photo": photo,
        "units": stock[leg.sku],
        "whole": product.replacement_cost,
        "part_cost": leg.cost,
        "part": leg.sku,
        "guide": leg.step,
        "policies": [
            {"ref": p.ref, "text": p.text} for p in (PROOF, DAMAGE, REVIEW, STOCK, COMPATIBLE)
        ],
        "finding": finding,
        "answers": answers,
        "drafts": drafts,
        "engine_ms": elapsed,
    }
