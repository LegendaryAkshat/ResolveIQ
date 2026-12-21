from types import SimpleNamespace

import pytest

from server.investigation import draft
from server.models import Check, Finding


@pytest.mark.parametrize("offline", [True, False])
def test_optional_drafting_cannot_edit_the_decision(monkeypatch, offline):
    monkeypatch.setenv("RESOLVEIQ_DRAFT_MODEL", "test-model")
    monkeypatch.setenv("OPENAI_API_KEY", "not-a-live-key")
    original = Finding(
        title="Missing hardware kit",
        issue="Missing part",
        part="LYN-HW-01",
        checks=[
            Check(
                title="Within warranty",
                detail="ORD-123",
                passed=True,
                source="§2.2",
                evidence="Supply a missing component within 14 days.",
            )
        ],
        outcome="replace",
        reasons=[],
        reply="Hi Maya, we can offer a hardware kit.",
    )

    def respond(**kwargs):
        assert "within 14 days" in kwargs["input"]
        assert "Maya" not in kwargs["input"] and "ORD-123" not in kwargs["input"]
        assert not kwargs["store"]
        if offline:
            raise TimeoutError
        return SimpleNamespace(output_text="we can offer a replacement kit.")

    monkeypatch.setattr(
        "openai.OpenAI", lambda **_: SimpleNamespace(responses=SimpleNamespace(create=respond))
    )
    result = draft({"finding": original}).get("finding", original)
    assert result.outcome == original.outcome
    assert result.part == original.part
    assert result.writer == ("Local template" if offline else "test-model")
    assert result.reply.startswith("Hi Maya, ")
