"""Supplier callbacks, stock intake and the irreversible approval boundary."""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from server import store
from server.main import create_app

START = datetime(2026, 12, 26, 11, 0, tzinfo=UTC)
MANAGER = {"X-Manager-Code": "local-test"}
SKU = "NOL-SC-01"


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("RESOLVEIQ_MANAGER_CODE", "local-test")
    monkeypatch.delenv("RESOLVEIQ_DRAFT_MODEL", raising=False)
    monkeypatch.setattr(store, "now", lambda: START)
    with TestClient(create_app(tmp_path / "queue.db", seed=False)) as api:
        yield api


def create(client, order):
    proof = f"Order: {order}\nSKU: NOL-03\nDate: 2026-12-12"
    return client.post(
        "/api/cases",
        data={
            "order": order,
            "customer": "Maya Rao",
            "product": "NOL-03",
            "complaint": "The seat cushion is missing.",
        },
        files={"invoice": ("bill.txt", proof)},
    ).json()


def act(client, case, action, route="supplier", headers=None, **kwargs):
    return client.post(
        f"/api/cases/{case['id']}/{route}",
        headers=headers,
        json={
            "version": case["version"],
            "note": "Warehouse follow-up",
            "action": action,
            **kwargs,
        },
    )


def start(client, order="CASE-010"):
    result = act(client, create(client, order), "source", "plan")
    assert result.status_code == 200, result.text
    return result.json()


def receive(client, case, quantity=1, reference="GRN-001"):
    return act(client, case, "receive", headers=MANAGER, quantity=quantity, reference=reference)


def workspace(client):
    return client.get("/api/workspace?include_operations=true").json()


def test_confirm_delay_follow_up_and_receipt(client, monkeypatch, tmp_path):
    case = start(client)
    assert case["supply"]["state"] == "Awaiting reply"
    assert case["supply"]["sku"] == SKU
    confirmed = act(client, case, "confirm", eta="2026-12-28").json()
    assert confirmed["supply"]["state"] == "Confirmed"
    assert "2026-12-28" in confirmed["reply"]
    assert act(client, case, "cancel").status_code == 409
    assert act(client, confirmed, "delay", eta="2026-12-28").status_code == 422
    delayed = act(client, confirmed, "delay", eta="2026-12-30").json()
    assert delayed["supply"]["follow_up_at"] == (START + timedelta(hours=12)).isoformat()
    assert workspace(client)["operations"]["cases"]["1"]["priority"] == "High"
    refreshed = act(client, delayed, "refresh", "plan").json()
    assert refreshed["status"] == "Sourcing"
    assert refreshed["supply"] == delayed["supply"]
    monkeypatch.setattr(store, "now", lambda: START + timedelta(hours=13))
    overdue = workspace(client)["operations"]["cases"]["1"]
    assert overdue["overdue"] and overdue["manager"]
    followed = act(client, refreshed, "follow_up").json()
    assert not workspace(client)["operations"]["cases"]["1"]["overdue"]
    monkeypatch.setattr(store, "now", lambda: START + timedelta(days=5))
    ready = receive(client, followed).json()
    assert ready["status"] == "In review" and ready["supply"]["delivery"] == "GRN-001"
    assert ready["created"] == case["created"] and ready["invoice"] == case["invoice"]
    assert workspace(client)["inventory"][SKU] == 1
    assert act(client, ready, "approve", "actions").status_code == 200
    assert workspace(client)["inventory"][SKU] == 0
    assert receive(client, ready).status_code == 409
    with TestClient(create_app(tmp_path / "queue.db", seed=False)) as reopened:
        assert workspace(reopened)["cases"][0]["status"] == "Approved"
        assert workspace(reopened)["inventory"][SKU] == 0


@pytest.mark.parametrize(
    "action,fields",
    [
        ("confirm", {}),
        ("confirm", {"eta": "2026-12-25"}),
        ("confirm", {"eta": "2028-01-01"}),
        ("confirm", {"eta": "2026-02-29"}),
        ("cancel", {"eta": "2026-12-28"}),
        ("delay", {"note": "   "}),
        ("follow_up", {"sku": "AAR-FL-01"}),
        ("receive", {"reference": "a", "quantity": 1}),
        ("receive", {"reference": "BAD!", "quantity": 1}),
        ("receive", {"reference": "REF-1", "quantity": 0}),
        ("receive", {"reference": "REF-1", "quantity": -1}),
        ("receive", {"reference": "REF-1", "quantity": 1001}),
        ("receive", {"reference": "REF-1", "quantity": True}),
        ("receive", {"reference": "REF-1", "quantity": 1.5}),
        ("receive", {"quantity": 1}),
        ("receive", {"reference": "REF-1", "quantity": 1, "sku": "NOL-SC-02"}),
    ],
)
def test_invalid_updates_do_not_mutate_stock_or_history(client, action, fields):
    case = start(client)
    before = workspace(client)
    assert act(client, case, action, headers=MANAGER, **fields).status_code == 422
    assert workspace(client) == before


def test_receipt_requires_manager_and_active_request(client, monkeypatch):
    case = create(client, "CASE-201")
    assert receive(client, case).status_code == 409
    started = act(client, case, "source", "plan").json()
    for headers in [{}, {"X-Manager-Code": "wrong"}]:
        assert (
            act(
                client, started, "receive", headers=headers, quantity=5, reference="REF-1"
            ).status_code
            == 403
        )
    monkeypatch.delenv("RESOLVEIQ_MANAGER_CODE")
    assert receive(client, started).status_code == 403
    assert workspace(client)["inventory"][SKU] == 0


@pytest.mark.parametrize("action", ["cancel", "unavailable"])
def test_return_to_planning_without_stock(client, action):
    case = start(client)
    returned = act(client, case, action).json()
    assert returned["status"] == "Escalated"
    assert returned["finding"]["options"][0]["kind"] == "substitute"
    assert receive(client, returned).status_code == 409
    assert (
        act(client, returned, "source", "plan").json()["supply"]["reference"]
        != case["supply"]["reference"]
    )
    assert workspace(client)["inventory"][SKU] == 0


def test_duplicate_requests_have_one_winner(client):
    first, second = create(client, "SAME-001"), create(client, "same-001")
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(lambda c: act(client, c, "source", "plan"), [first, second]))
    assert sorted(x.status_code for x in responses) == [200, 409]
    assert sum(c["status"] == "Sourcing" for c in workspace(client)["cases"]) == 1
    other = first if responses[0].status_code == 409 else second
    proposal = act(client, other, "propose", "plan", sku="NOL-SC-02").json()
    assert act(client, proposal, "approve", "plan", headers=MANAGER).status_code == 409


def test_partial_shipment_rechecks_urgent_case_first_and_blocks_replay(client, tmp_path):
    older = start(client, "OTHER-11")
    urgent = act(client, start(client, "OTHER-21"), "delay").json()
    updated = receive(client, older).json()
    assert updated["status"] == "Sourcing"
    saved = workspace(client)["cases"]
    assert saved[0]["id"] == urgent["id"] and saved[0]["status"] == "In review"
    assert workspace(client)["inventory"][SKU] == 1
    assert receive(client, updated, reference="grn-001").status_code == 409
    assert act(client, saved[0], "approve", "actions").status_code == 200
    with TestClient(create_app(tmp_path / "queue.db", seed=False)) as reopened:
        assert receive(reopened, updated, reference="GRN-001").status_code == 409
        assert (
            receive(reopened, updated, quantity=4, reference="GRN-002").json()["status"]
            == "In review"
        )
        assert workspace(reopened)["inventory"][SKU] == 4


def test_concurrent_receipt_only_credits_stock_once(client):
    case = start(client)
    with ThreadPoolExecutor(max_workers=2) as pool:
        codes = list(pool.map(lambda _: receive(client, case, 3).status_code, range(2)))
    assert sorted(codes) == [200, 409]
    assert workspace(client)["inventory"][SKU] == 3


def test_failing_recheck_rolls_back_delivery_and_reference(client, monkeypatch):
    from server import sourcing

    case = start(client)
    before = workspace(client)

    def conflict(*args):
        raise store.Conflict("A review failed.")

    with monkeypatch.context() as patch:
        patch.setattr(sourcing, "finish", conflict)
        assert receive(client, case).status_code == 409
    assert workspace(client) == before
    assert receive(client, case).status_code == 200


def test_eta_uses_end_of_day_in_india(client, monkeypatch):
    case = act(client, start(client), "confirm", eta="2026-12-26").json()
    deadline = datetime(2026, 12, 26, 18, 30, tzinfo=UTC)
    assert datetime.fromisoformat(case["supply"]["follow_up_at"]) == deadline
    monkeypatch.setattr(store, "now", lambda: deadline)
    assert workspace(client)["operations"]["cases"]["1"]["overdue"]
    delayed = act(client, case, "delay").json()
    assert delayed["supply"]["eta"] is None
    assert "2026-12-26" not in delayed["reply"]
