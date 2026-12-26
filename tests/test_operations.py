"""SLA boundaries use explicit clocks, independent of the host time zone."""

from datetime import UTC, datetime, timedelta

import pytest

from server import operations, store

OPENED = datetime(2026, 12, 22, 18, 29, tzinfo=UTC)


def record(status="In review", issue="Missing part", complaint="A bolt is missing."):
    return {
        "id": 1,
        "status": status,
        "product": "AAR-01",
        "created": OPENED.isoformat(),
        "complaint": complaint,
        "events": [],
        "finding": {"issue": issue, "part": "AAR-HW-02"},
    }


@pytest.mark.parametrize(
    ("issue", "hours"), [("Missing part", 48), ("Damage", 24), ("Unclear", 48)]
)
def test_service_boundaries(issue, hours):
    case = record(issue=issue)
    due = OPENED + timedelta(hours=hours)
    assert operations.triage(case, OPENED)["priority"] == "Normal"
    assert operations.triage(case, due - timedelta(hours=6))["priority"] == "High"
    assert not operations.triage(case, due - timedelta(seconds=1))["overdue"]
    late = operations.triage(case, due)
    assert late["overdue"] and late["manager"] and late["priority"] == "Urgent"
    assert late["target"] == due


@pytest.mark.parametrize(
    "word", ["hurt", "burned", "dangerous", "collapsed", "unsafe", "fell", "injured"]
)
def test_safety_reports_go_directly_to_manager(word):
    case = record("Escalated", "Damage", f"The front leg cracked and I {word}.")
    result = operations.triage(case, OPENED)
    assert result["priority"] == "Urgent"
    assert result["manager"] and not result["overdue"]
    assert result["target"] == OPENED + timedelta(hours=4)


@pytest.mark.parametrize(
    ("status", "title", "hours"),
    [
        ("Waiting", "Evidence request prepared", 24),
        ("Waiting", "Photo request prepared", 24),
        ("Manager review", "Manager approval requested", 12),
        ("Sourcing", "Sourcing requested", 24),
    ],
)
def test_draft_edits_do_not_reset_follow_ups(status, title, hours):
    case = record(status)
    requested = OPENED + timedelta(hours=2)
    case["events"] = [
        store.event(title, "", requested),
        store.event("Reply edited", "", requested + timedelta(hours=10)),
    ]
    task = operations.triage(case, requested + timedelta(hours=hours))
    assert task["manager"] and task["overdue"]
    assert task["due"] == requested + timedelta(hours=hours)
    assert task["target"] == OPENED + timedelta(hours=48)


def test_late_supplier_reply_never_extends_original_target():
    case = record("Sourcing")
    case["supply"] = {
        "follow_up_at": (OPENED + timedelta(days=5)).isoformat(),
        "state": "Confirmed",
    }
    task = operations.triage(case, OPENED + timedelta(days=2))
    assert task["due"] == task["target"] and task["overdue"]


@pytest.mark.parametrize(
    ("status", "title", "seconds", "saved"),
    [
        ("Approved", "Replacement approved", 0, 6310),
        ("Approved", "Manager approved replacement", 1, 5840),
        ("Closed", "Closed after review", -1, 0),
    ],
)
def test_terminal_time_and_cost_are_stable_after_edits(status, title, seconds, saved):
    case = record(status)
    if title.startswith("Manager"):
        case["fulfillment"] = {"savings": saved}
    decision = OPENED + timedelta(hours=48, seconds=seconds)
    case["events"] = [
        store.event(title, "", decision),
        store.event("Reply edited", "", decision + timedelta(days=4)),
    ]
    row = operations.snapshot([case], decision + timedelta(days=6))["cases"][1]
    assert row["priority"] == "Done" and not row["manager"] and not row["overdue"]
    assert row["on_time"] == (seconds <= 0)
    assert row["duration"] == 48 * 3600 + seconds and row["savings"] == saved
    assert row["completed"] == decision


def test_zero_savings_and_ist_midnight():
    case = record("Approved")
    case["fulfillment"] = {"savings": 0}
    midnight = OPENED + timedelta(minutes=1)
    case["events"] = [store.event("Manager approved replacement", "", midnight)]
    row = operations.snapshot([case], midnight)["cases"][1]
    assert row["savings"] == 0
    assert row["opened_day"].day == 22 and row["resolved_day"].day == 23
    assert operations.snapshot([], midnight)["cases"] == {}
    assert operations.savings(record("In review")) == 0
