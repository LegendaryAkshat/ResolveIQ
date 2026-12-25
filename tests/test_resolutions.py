"""Exercise the reviewer and manager paths against real SQLite transactions."""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from server import store
from server.catalog import CATALOG, SUBSTITUTES, service_stock
from server.investigation import replacement_options
from server.main import create_app

ORIGINAL = "NOL-SC-01"
ALTERNATE = "NOL-SC-02"
SOFA = "NOL-03"
MANAGER = {"X-Manager-Code": "test-only-approval-key"}


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("RESOLVEIQ_MANAGER_CODE", MANAGER["X-Manager-Code"])
    monkeypatch.delenv("RESOLVEIQ_DRAFT_MODEL", raising=False)
    with TestClient(create_app(tmp_path / "plans.db", seed=False)) as session:
        yield session


def stock(client):
    return client.get("/api/workspace").json()["inventory"]


def change_stock(tmp_path, sku, units):
    with store.connection(tmp_path / "plans.db") as db:
        db.execute("UPDATE inventory SET units=? WHERE sku=?", (units, sku))


def claim(
    client,
    order="ORD-7788",
    *,
    text="The seat cushion is missing from the sofa.",
    age=1,
    invoice_order=None,
):
    purchased = datetime.now(UTC).date() - timedelta(days=age)
    proof = f"Order: {invoice_order or order}\nSKU: {SOFA}\nDate: {purchased}"
    result = client.post(
        "/api/cases",
        data={"order": order, "customer": "Sara Sharma", "product": SOFA, "complaint": text},
        files={"invoice": ("proof.txt", proof)},
    )
    assert result.status_code == 201
    return result.json()


def decide(client, case, action, *, note="Checked fit and availability.", headers=None, **fields):
    return client.post(
        f"/api/cases/{case['id']}/plan",
        json={"action": action, "note": note, "version": case["version"], **fields},
        headers=headers,
    )


def propose(client, case, sku=ALTERNATE):
    response = decide(client, case, "propose", sku=sku)
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["status"] == "Manager review"
    return result


def ordinary_approval(client, case):
    return client.post(
        f"/api/cases/{case['id']}/actions", json={"action": "approve", "version": case["version"]}
    )


def test_manager_approval_reserves_only_the_substitute(client, tmp_path):
    before = stock(client)
    case = claim(client)
    options = case["finding"]["options"]
    assert [o["kind"] for o in options] == ["substitute", "source"]
    assert options[0]["sku"] == ALTERNATE
    assert options[0]["savings"] == 28990 - 2650
    assert options[0]["policy"] == "§4.2"
    assert "out of stock" in case["reply"]
    pending = propose(client, case)
    assert stock(client) == before
    assert "approved" not in pending["reply"]
    assert ordinary_approval(client, pending).status_code == 409
    assert decide(client, pending, "source").status_code == 409
    assert decide(client, pending, "refresh").status_code == 409
    assert decide(client, pending, "approve", headers=MANAGER, sku=SOFA).status_code == 409
    response = decide(
        client, pending, "approve", headers=MANAGER, note="Customer accepts the substitute."
    )
    approved = response.json()
    assert approved["status"] == "Approved"
    assert approved["fulfillment"] == options[0] and "proposal" not in approved
    assert approved["finding"]["part"] == ORIGINAL
    assert "compatible" in approved["reply"]
    assert "Customer accepts" in approved["events"][-1]["detail"]
    assert "§4.2" in approved["events"][-1]["detail"]
    assert decide(client, pending, "approve", headers=MANAGER).status_code == 409
    assert decide(client, approved, "refresh").status_code == 409
    assert stock(client) == {**before, ALTERNATE: before[ALTERNATE] - 1}
    with TestClient(create_app(tmp_path / "plans.db", seed=False)) as reopened:
        saved = reopened.get("/api/workspace")
        assert MANAGER["X-Manager-Code"] not in saved.text
        assert saved.json()["cases"][0] == approved
        assert stock(reopened) == stock(client)


@pytest.mark.parametrize("action", ["approve", "decline"])
def test_decisions_require_manager_and_reason(client, monkeypatch, action):
    pending = propose(client, claim(client))
    before = client.get("/api/workspace").json()
    assert decide(client, pending, action).status_code == 403
    assert decide(client, pending, action, headers={"X-Manager-Code": "wrong"}).status_code == 403
    assert decide(client, pending, action, headers=MANAGER, note="   ").status_code == 409
    assert client.get("/api/workspace").json() == before
    monkeypatch.delenv("RESOLVEIQ_MANAGER_CODE")
    assert decide(client, pending, action, headers=MANAGER).status_code == 403
    assert client.get("/api/workspace").json()["manager_enabled"] is False


@pytest.mark.parametrize("action", ["decline", "withdraw"])
def test_returning_a_proposal_keeps_every_unit(client, action):
    before = stock(client)
    pending = propose(client, claim(client))
    returned = decide(
        client,
        pending,
        action,
        headers=MANAGER if action == "decline" else None,
        note="Customer prefers the original.",
    ).json()
    assert returned["status"] == "Escalated"
    assert "proposal" not in returned
    assert "Customer prefers" in returned["events"][-1]["detail"]
    assert decide(client, pending, "approve", headers=MANAGER).status_code == 409
    assert decide(client, returned, "source").json()["status"] == "Sourcing"
    assert stock(client) == before


@pytest.mark.parametrize("sku", ["AAR-FL-03", ORIGINAL, "NOL-FT-02", SOFA, "NONE", None])
def test_no_arbitrary_substitution_or_product_exchange(client, sku):
    case = claim(client)
    assert decide(client, case, "propose", sku=sku).status_code == 409
    assert decide(client, case, "propose", sku=ALTERNATE, cost=1).status_code == 422
    assert decide(client, case, "approve", headers=MANAGER).status_code == 409
    assert decide(client, case, "propose", sku=ALTERNATE, note=" ").status_code == 409


@pytest.mark.parametrize(
    "changes",
    [
        {"age": 15},
        {"age": -1},
        {"invoice_order": "ORD-999"},
        {"text": "Both seat cushions are missing."},
        {"text": "The cushion cover is missing."},
        {"text": "The seat cushion is torn."},
        {"text": "The seat cushion was ripped and I got hurt."},
        {"text": "The seat cushion is not missing."},
    ],
)
def test_other_failures_never_offer_replacements(client, changes):
    case = claim(client, **changes)
    assert not case["finding"]["options"]
    assert decide(client, case, "propose", sku=ALTERNATE).status_code == 409
    assert decide(client, case, "source").status_code == 409
    assert decide(client, case, "refresh").status_code == 409


def test_sourcing_rechecks_availability_with_the_original_report_date(
    client, tmp_path, monkeypatch
):
    case = claim(client, age=14)
    before = stock(client)
    sourcing = decide(client, case, "source").json()
    assert sourcing["status"] == "Sourcing"
    assert stock(client) == before
    assert ordinary_approval(client, sourcing).status_code == 409
    assert decide(client, sourcing, "source").status_code == 409
    change_stock(tmp_path, ORIGINAL, 1)
    later = datetime.fromisoformat(case["created"]) + timedelta(days=30)
    monkeypatch.setattr(store, "now", lambda: later)
    ready = decide(client, sourcing, "refresh", note="").json()
    assert ready["status"] == "In review"
    assert ready["created"] == case["created"] and not ready["finding"]["options"]
    assert stock(client)[ORIGINAL] == 1
    assert ordinary_approval(client, ready).status_code == 200
    assert stock(client) == before


def test_whole_unit_requires_no_compatible_stock_and_conflicts_with_part(client, tmp_path):
    change_stock(tmp_path, ALTERNATE, 0)
    case = claim(client)
    assert [o["kind"] for o in case["finding"]["options"]] == ["source", "exchange"]
    pending = propose(client, case, SOFA)
    approved = decide(client, pending, "approve", headers=MANAGER).json()
    assert approved["fulfillment"]["savings"] == 0
    assert stock(client)[SOFA] == 0
    other_part = claim(client, text="A sofa foot is missing.")
    assert ordinary_approval(client, other_part).status_code == 409
    assert stock(client)["NOL-FT-02"] == 4
    assert [o["kind"] for o in claim(client, "OTHER-5")["finding"]["options"]] == ["source"]


def test_existing_part_blocks_whole_unit_for_same_order(client, tmp_path):
    change_stock(tmp_path, ALTERNATE, 0)
    assert (
        ordinary_approval(client, claim(client, text="A sofa foot is missing.")).status_code == 200
    )
    pending = propose(client, claim(client), SOFA)
    assert decide(client, pending, "approve", headers=MANAGER).status_code == 409
    assert stock(client)[SOFA] == 1


def test_substitution_blocks_duplicate_claim_even_after_restock(client, tmp_path):
    pending = propose(client, claim(client))
    assert decide(client, pending, "approve", headers=MANAGER).status_code == 200
    change_stock(tmp_path, ORIGINAL, 1)
    duplicate = claim(client)
    assert ordinary_approval(client, duplicate).status_code == 409
    assert stock(client)[ORIGINAL] == 1


def test_new_shortage_and_restock_cancel_stale_choices(client, tmp_path):
    change_stock(tmp_path, ORIGINAL, 1)
    eligible = claim(client)
    change_stock(tmp_path, ORIGINAL, 0)
    assert ordinary_approval(client, eligible).status_code == 409
    refreshed = decide(client, eligible, "refresh").json()
    pending = propose(client, refreshed)
    change_stock(tmp_path, ORIGINAL, 1)
    assert decide(client, pending, "approve", headers=MANAGER).status_code == 409
    assert stock(client)[ALTERNATE] == 3
    assert decide(client, pending, "withdraw").json()["status"] == "In review"


def test_last_substitute_has_one_winner(client, tmp_path):
    change_stock(tmp_path, ALTERNATE, 1)
    pending = [propose(client, claim(client, f"LAST-{i}")) for i in range(2)]
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda c: decide(client, c, "approve", headers=MANAGER), pending))
    assert sorted(r.status_code for r in results) == [200, 409]
    assert stock(client)[ALTERNATE] == 0
    assert stock(client)[SOFA] == 1


def test_all_catalog_options_are_scoped_to_the_exact_part():
    inventory = service_stock()
    for product in CATALOG.values():
        for part in product.parts:
            options = replacement_options(product, part, {**inventory, part.sku: 0})
            substitutes = [o for o in options if o.kind == "substitute"]
            assert {o.sku for o in substitutes} == {
                a.sku for a in SUBSTITUTES if a.original == part.sku
            }
            assert sum(o.kind == "source" for o in options) == 1
            assert all(o.savings == product.replacement_cost - o.cost for o in options)
            assert bool(substitutes) != any(o.kind == "exchange" for o in options)


def test_service_parts_are_ranked_by_price_and_stock():
    desk = CATALOG["LYN-02"]
    kit = desk.parts[0]
    stock = service_stock()
    assert replacement_options(desk, kit, stock) == []
    stock[kit.sku] = 0
    options = replacement_options(desk, kit, stock)
    assert [o.sku for o in options] == ["LYN-HW-03", "LYN-HW-04", kit.sku]
    stock["LYN-HW-03"] = 0
    assert replacement_options(desk, kit, stock)[0].sku == "LYN-HW-04"


@pytest.mark.parametrize(
    ("stock_mode", "route", "kinds"),
    [
        ("catalog", "refer", ["substitute", "source"]),
        ("restocked", "replace", []),
        ("service", "refer", ["substitute", "source"]),
        ("unit", "refer", ["source", "exchange"]),
        ("empty", "refer", ["source"]),
    ],
)
def test_simulated_availability_is_read_only(client, stock_mode, route, kinds):
    before = client.get("/api/workspace").json()
    result = client.post(
        "/api/lab/run",
        data={
            "order": "TEST-38",
            "complaint": "A seat cushion is missing.",
            "product": SOFA,
            "reported": "2026-12-25",
            "stock_mode": stock_mode,
        },
        files={"invoice": ("proof.txt", "Order: TEST-38\nSKU: NOL-03\nDate: 2026-12-20")},
    ).json()["finding"]
    assert result["outcome"] == route
    assert [o["kind"] for o in result["options"]] == kinds
    assert client.get("/api/workspace").json() == before


def test_refresh_of_an_older_shortage_requires_a_new_proposal(client, tmp_path):
    case = claim(client)
    with store.connection(tmp_path / "plans.db") as db:
        record = store.get_case(db, case["id"])
        del record["finding"]["options"]
        store.save_case(db, case["id"], record)
    assert decide(client, case, "propose", sku=ALTERNATE).status_code == 409
    revised = decide(client, case, "refresh").json()
    assert revised["finding"]["options"][0]["sku"] == ALTERNATE
    assert revised["created"] == case["created"]


def test_manager_cannot_approve_changed_terms(client, tmp_path):
    pending = propose(client, claim(client))
    before = stock(client)
    with store.connection(tmp_path / "plans.db") as db:
        record = store.get_case(db, pending["id"])
        record["proposal"]["option"]["cost"] += 100
        store.save_case(db, pending["id"], record)
    assert decide(client, pending, "approve", headers=MANAGER).status_code == 409
    assert stock(client) == before


def test_racing_manager_decisions_record_only_one_outcome(client):
    pending = propose(client, claim(client))
    before = stock(client)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(
            pool.map(lambda a: decide(client, pending, a, headers=MANAGER), ["approve", "decline"])
        )
    assert sorted(r.status_code for r in results) == [200, 409]
    final = client.get("/api/workspace").json()["cases"][0]
    assert final["version"] == pending["version"] + 1
    assert stock(client)[ALTERNATE] == before[ALTERNATE] - int(final["status"] == "Approved")


def test_last_exchange_is_blocked_if_a_substitute_returns(client, tmp_path):
    change_stock(tmp_path, ALTERNATE, 0)
    pending = propose(client, claim(client), SOFA)
    change_stock(tmp_path, ALTERNATE, 1)
    assert decide(client, pending, "approve", headers=MANAGER).status_code == 409
    assert stock(client)[SOFA] == 1
    changed = decide(client, pending, "decline", headers=MANAGER).json()
    assert changed["finding"]["options"][0]["sku"] == ALTERNATE
