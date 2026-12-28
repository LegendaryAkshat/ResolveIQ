"""Public examples must not cross the authenticated workspace boundary."""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from typing import get_args

import pytest
from fastapi.testclient import TestClient

from server import assistant, demo, main, operations, store
from server.catalog import service_stock
from server.models import Photo
from tests.client import ACCOUNT


@pytest.fixture
def guest(tmp_path, monkeypatch):
    demo._run.cache_clear()
    monkeypatch.setenv("RESOLVEIQ_DRAFT_MODEL", "must-not-be-called")

    def offline(*_):
        return Photo(result="unavailable")

    monkeypatch.setattr(demo.vision, "inspect_photo", offline)
    path = tmp_path / "demo.sqlite3"
    with TestClient(
        main.create_app(path, accounts={"test": ACCOUNT}, seed=False),
        headers={"X-ResolveIQ": "workspace"},
    ) as api:
        with store.connection(path) as db:
            db.execute("UPDATE inventory SET units=777")
        yield api
        with store.connection(path) as db:
            assert not store.cases(db)
            assert all(v == 777 for v in store.inventory(db).values())
            assert not db.execute("SELECT * FROM sessions").fetchone()
            assert not db.execute("SELECT * FROM reservations").fetchone()
    demo._run.cache_clear()


@pytest.mark.parametrize(
    ("mode", "route"),
    [("repair", "replace"), ("shortage", "refer"), ("conflict", "refer"), ("no-photo", "request")],
)
def test_public_examples_are_read_only(guest, mode, route):
    path = f"/api/demo/{mode}"
    r = guest.get(path + "?order=HIDDEN&stock=777&customer=Buyer")
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    assert "set-cookie" not in r.headers and "HIDDEN" not in r.text
    data = r.json()
    assert guest.get(path).json() == data and data["units"] in (0, 12)
    assert data["finding"]["outcome"] == route
    assert data["finding"]["writer"] == "Local template"
    assert bool(data["finding"]["options"]) == (mode == "shortage")
    assert ("approved" in data["drafts"]) == (mode in ("repair", "shortage"))
    assert ("manager" in data["drafts"]) == (mode == "shortage")
    if mode != "no-photo":
        assert "Labeled sample" in data["photo"]["detail"]
    assert all(item["sources"] for item in data["answers"])
    assert "Asha" in data["drafts"]["review"] and "Aarhus" in data["drafts"]["review"]
    assert guest.post(path, json={"action": "approve"}).status_code == 405
    assert guest.get("/api/workspace").status_code == 401
    assert (
        guest.post("/api/cases/1/actions", json={"action": "approve", "version": 1}).status_code
        == 401
    )


def test_no_public_input_or_shared_state(guest):
    assert guest.get("/api/demo/private").status_code == 422
    assert guest.get("/api/demo/1").status_code == 422
    assert guest.post("/api/lab/run").status_code == 401
    with ThreadPoolExecutor(max_workers=6) as pool:
        modes = list(get_args(demo.Scenario)) * 3
        data = list(pool.map(demo.walkthrough, modes))
    assert demo._run.cache_info().misses == 4
    assert [d["units"] for d in data] == [12, 12, 0, 12] * 3


def test_inconclusive_photo_cannot_trigger_simulated_approval(guest, monkeypatch):
    monkeypatch.setattr(
        demo.vision, "inspect_photo", lambda *_: Photo(result="unclear", comparison="mismatch")
    )
    result = guest.get("/api/demo/repair").json()
    assert result["finding"]["outcome"] == "refer" and set(result["drafts"]) == {"review"}


def test_conversational_questions_follow_current_evidence(guest):
    data = guest.get("/api/demo/repair").json()
    case = {
        **data,
        "product": data["sku"],
        "version": 1,
        "created": demo.REPORTED.isoformat(),
        "status": "In review",
        "events": [],
    }
    stock = service_stock()

    def ask(question):
        return assistant.answer(1, case, question, stock, demo.REPORTED)

    assert "₹5,840" in ask("How much could we save?")["answer"]
    assert ask("What would change this decision?")["sources"]
    stock["AAR-FL-01"] = 0
    assert "₹" not in ask("How much could we save?")["answer"]
    case["contact"] = {"pending": demo.REPORTED.isoformat()}
    assert "reply" in ask("What would change this decision?")["answer"]
    assert ask("Approve this order")["topic"] == "Read only"


@pytest.mark.parametrize(
    "injury",
    [
        "cut my hand",
        "cut my left hand",
        "sliced my daughter’s thumb",
        "my toes were crushed",
        "my knee was punctured",
        "sliced his thumb",
        "punctured her foot",
        "pinched my fingers",
        "my skin was cut",
        "my arm got crushed",
        "I bled",
        "electric shock",
    ],
)
def test_safety_wording(injury):
    now = datetime.now(UTC)
    case = {
        "status": "Escalated",
        "finding": {"issue": "Damage"},
        "complaint": injury,
        "events": [],
        "created": now.isoformat(),
    }
    triage = operations.triage(case, now)
    assert triage["manager"] and triage["priority"] == "Urgent"
    assert not operations.SAFETY.search("The drawer has a cut out handle.")
