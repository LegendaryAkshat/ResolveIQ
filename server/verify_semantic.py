"""Mandatory runtime verification for the local MiniLM safety & policy classifiers.

Executed inside the built Docker image in CI (where real MiniLM weights and
model artifacts are guaranteed present) so silent fallback can never pass CI.
"""

from __future__ import annotations

import tempfile
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from unittest import TestCase

from . import communication, operations, retrieval, store
from .catalog import service_stock
from .investigation import investigate
from .models import Acknowledge, Action, Claim, ContactMessage, Invoice, Photo
from .safety import assess_safety
from .semantic_classifier import (
    DEFAULT_ARTIFACT,
    clear_cache,
    load_model,
    predict_safety,
    split_chunks,
)

# Realistic injury phrasing that bypasses literal deterministic keywords but
# triggers the calibrated MiniLM safety head.
SEMANTIC_ONLY_INJURY = (
    "Opening the cabinet door caused a metal bracket to swing loose and strike "
    "my cheek right beside my eye."
)


def verify() -> None:
    if not retrieval.ready():
        raise RuntimeError("Real MiniLM weights are missing or wrong size.")
    clear_cache()
    model, err = load_model(DEFAULT_ARTIFACT)
    if model is None:
        raise RuntimeError(f"Safety artifact failed validation: {err}")

    # 1. Verify tokenizer-aware chunking never exceeds 256 tokens (incl. special tokens).
    raw_tok = retrieval.raw_tokenizer()
    stress = " ".join(["ORD-2026-998877/AAR-FL-01"] * 150) + " " + SEMANTIC_ONLY_INJURY
    chunks = split_chunks(stress)
    if len(chunks) < 2:
        raise RuntimeError(f"Expected multiple chunks for long SKU text; got {len(chunks)}")
    for chunk in chunks:
        tok_len = len(raw_tok.encode(chunk).ids)
        if tok_len > 256:
            raise RuntimeError(f"Chunk exceeded 256-token MiniLM limit: {tok_len}")
    if not any("cheek" in c and "eye" in c for c in chunks):
        raise RuntimeError("Trailing safety text dropped during tokenizer-aware chunking.")

    # 2. Verify real semantic-only safety escalation on investigation + triage.
    det = assess_safety(SEMANTIC_ONLY_INJURY)
    if det.flagged:
        raise RuntimeError("Probe unexpectedly matched deterministic rules; update probe.")
    sem = predict_safety(SEMANTIC_ONLY_INJURY)
    if not sem.available or not sem.flagged:
        raise RuntimeError(f"MiniLM failed to catch semantic-only injury probe: {sem}")

    opened = datetime(2026, 12, 28, 10, 0, tzinfo=UTC)
    claim = Claim(
        customer="Verify Buyer",
        order="ORD-SEMVER",
        product="ELM-04",
        complaint=SEMANTIC_ONLY_INJURY,
    )
    inv = Invoice(order="ORD-SEMVER", product="ELM-04", purchased=date(2026, 12, 25), method="Text")
    photo = Photo(
        result="damage",
        signal="scratch",
        comparison="similar",
        score=0.91,
        similarity=0.84,
        detail="Controlled scratch.",
    )
    finding = investigate(claim, inv, photo, date(2026, 12, 28), service_stock(), local_only=True)
    assert finding.outcome == "refer", finding
    assert finding.safety_source == "minilm", finding
    assert finding.options == [], finding
    case = {
        "status": "Escalated",
        "created": opened.isoformat(),
        "complaint": claim.complaint,
        "finding": finding.model_dump(),
        "events": [],
        "contact": {},
    }
    tri = operations.triage(case, opened)
    assert tri["priority"] == "Urgent", tri
    assert tri["manager"] is True, tri
    assert round((tri["target"] - opened).total_seconds() / 3600) == 4, tri

    # 3. Verify incoming follow-up safety reply blocks ordinary agent ack & approval.
    replied_at = opened + timedelta(hours=8)
    with tempfile.TemporaryDirectory() as tmp:
        db_path = Path(tmp) / "verify.sqlite3"
        store.initialize(db_path, False)
        with store.connection(db_path) as db:
            created = store.create_case(
                db,
                Claim(
                    customer="Verify Buyer",
                    order="ORD-SEMFUP",
                    product="AAR-01",
                    complaint="One front leg has a scratch.",
                ),
                (b"Order ID: ORD-SEMFUP\nSKU: AAR-01\nDate: 2026-12-25", "inv.txt"),
                None,
                sample_time=opened,
            )
        with store.connection(db_path) as db:
            replied = communication.record(
                db,
                created["id"],
                ContactMessage(
                    version=created["version"],
                    action="incoming",
                    channel="Email",
                    text=SEMANTIC_ONLY_INJURY,
                ),
                at=replied_at,
            )
        assert replied["contact"].get("safety") is True
        assert replied["contact"].get("safety_source") == "minilm"
        with store.connection(db_path) as db:
            try:
                communication.record(
                    db,
                    created["id"],
                    Acknowledge(version=replied["version"], action="reviewed", note="Agent ack"),
                    manager=False,
                )
            except PermissionError:
                pass
            else:
                raise RuntimeError("Ordinary agent acknowledged semantic safety reply!")
        with store.connection(db_path) as db:
            try:
                store.review(
                    db, created["id"], Action(action="approve", version=replied["version"])
                )
            except store.Conflict:
                pass
            else:
                raise RuntimeError("Approval succeeded on case with semantic safety reply!")

        # 4. Verify corrupt/missing artifact fails safe cleanly.
        bad = Path(tmp) / "corrupt.json"
        bad.write_text("{corrupt", encoding="utf-8")
        # Assert the expected diagnostic without emitting a spurious CI warning.
        with TestCase().assertLogs(level="WARNING") as captured:
            res_bad = predict_safety(SEMANTIC_ONLY_INJURY, artifact_path=bad)
        assert len(captured.records) == 1
        assert "invalid artifact" in captured.records[0].getMessage()
        assert res_bad.available is False and res_bad.flagged is False
        res_miss = predict_safety(SEMANTIC_ONLY_INJURY, artifact_path=Path(tmp) / "missing.json")
        assert res_miss.available is False and res_miss.flagged is False

    print(
        f"Semantic safety verification passed ({model.model_version}, sha256={model.sha256[:12]}, "
        f"p={sem.probability:.4f}, chunks={len(chunks)})."
    )


if __name__ == "__main__":
    verify()
