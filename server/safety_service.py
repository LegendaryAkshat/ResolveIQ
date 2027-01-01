"""Shared safety assessment service for investigations and customer replies.

Unifies deterministic `server/safety.py` rules with the calibrated local MiniLM
safety classifier (`server/semantic_classifier.py`). Deterministic rules stay
authoritative; missing or degraded semantic inference is reported explicitly
without crashing or bypassing deterministic protections.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from .safety import assess_safety
from .semantic_classifier import predict_safety

SafetySource = Literal["rules", "minilm", "hybrid"]


@dataclass(frozen=True)
class SafetyDecision:
    flagged: bool
    source: SafetySource | None
    probability: float | None
    reasons: tuple[str, ...]
    semantic_available: bool
    semantic_error: str | None = None
    model_version: str | None = None


def assess_text_safety(text: str, *, skip_semantic: bool = False) -> SafetyDecision:
    """Assess physical safety hazards in untrusted complaint or reply text."""
    det = assess_safety(text)
    if skip_semantic:
        return SafetyDecision(
            flagged=det.flagged,
            source="rules" if det.flagged else None,
            probability=None,
            reasons=("A safety concern requires priority human review.",) if det.flagged else (),
            semantic_available=False,
            semantic_error="skipped",
        )
    sem = predict_safety(text)
    sem_flagged = bool(sem.available and sem.flagged)
    source: SafetySource | None = (
        "hybrid"
        if det.flagged and sem_flagged
        else "rules"
        if det.flagged
        else "minilm"
        if sem_flagged
        else None
    )
    reasons: list[str] = []
    if source is not None:
        if det.flagged:
            reasons.append("A safety concern requires priority human review.")
        else:
            reasons.append(
                f"Semantic safety review triggered ({sem.model_version or 'minilm'}, "
                f"p={sem.probability:.2f})."
            )
    return SafetyDecision(
        flagged=source is not None,
        source=source,
        probability=sem.probability,
        reasons=tuple(reasons),
        semantic_available=sem.available,
        semantic_error=sem.error,
        model_version=sem.model_version,
    )


def has_case_safety(case: dict) -> bool:
    """True when any initial finding or follow-up message flagged a safety concern."""
    contact = case.get("contact") or {}
    finding = case.get("finding") or {}
    return bool(
        contact.get("safety")
        or contact.get("safety_history")
        or contact.get("safety_reported_at")
        or finding.get("safety_source")
        or assess_safety(case.get("complaint", "")).flagged
    )


def incoming_reply_texts(case: dict) -> list[str]:
    """Return every incoming customer reply recorded on the case."""
    return [
        event["detail"]
        for event in case.get("events", [])
        if event.get("title") == "Customer replied" and event.get("detail")
    ]
