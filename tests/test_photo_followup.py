"""A disputed photo can be corrected without clearing a separate policy failure."""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

import pytest

from server import store, vision
from server.invoice import clean_image
from server.models import Photo
from tests.client import TestClient, create_app

PHOTOS = vision.PUBLIC / "inspection"
ORDER = "ORD-78321"
CLAIM = {
    "order": ORDER,
    "customer": "Maya Shah",
    "product": "AAR-01",
    "complaint": "The front right leg split when I unpacked the chair.",
}


def photo(name):
    return ("view.webp", (PHOTOS / (name + ".webp")).read_bytes())


def receipt(age=1, order=ORDER, product="AAR-01"):
    purchased = store.now().date() - timedelta(days=age)
    return ("proof.txt", f"Order: {order}\nSKU: {product}\nDate: {purchased}")


def create(client, text=CLAIM["complaint"], proof=None, image="sofa"):
    result = client.post(
        "/api/cases",
        data={**CLAIM, "complaint": text},
        files={"invoice": proof or receipt(), "photo": photo(image)},
    )
    assert result.status_code == 201
    return result.json()


def action(client, item, name, note=""):
    return client.post(
        f"/api/cases/{item['id']}/actions",
        json={"version": item["version"], "action": name, "note": note},
    )


def upload(client, item, name="snapped", proof=None):
    files = {"photo": photo(name)} if name else {}
    if proof:
        files["invoice"] = proof
    return client.post(
        f"/api/cases/{item['id']}/evidence", data={"version": item["version"]}, files=files
    )


def units(client, sku="AAR-FL-01"):
    return client.get("/api/workspace").json()["inventory"][sku]


@pytest.fixture
def demo(tmp_path, monkeypatch):
    monkeypatch.delenv("RESOLVEIQ_DRAFT_MODEL", raising=False)
    return create_app(tmp_path / "claims.db", seed=False)


@pytest.fixture
def client(demo, monkeypatch):
    # Keep the workflow executable in CI without the optional CLIP download.
    correct = clean_image(photo("snapped")[1])

    def inspect(raw, sku):
        if raw == correct:
            return Photo(result="damage", signal="break", comparison="similar", score=0.92)
        return Photo(result="unclear", signal="intact", comparison="mismatch", detail="Wrong item")

    monkeypatch.setattr(store, "inspect_photo", inspect)
    with TestClient(demo) as session:
        yield session


def check_follow_up(client):
    initial = units(client)
    case = create(client)
    assert case["status"] == "Escalated"
    assert case["photo"]["comparison"] == "mismatch"
    assert action(client, case, "approve").status_code == 409
    assert upload(client, case).status_code == 409

    waiting = action(client, case, "request_photo").json()
    assert waiting["status"] == "Waiting"
    assert "front leg" in waiting["reply"] and ORDER in waiting["reply"]
    assert action(client, case, "request_photo").status_code == 409
    assert action(client, waiting, "approve").status_code == 409
    assert upload(client, waiting, "sofa").status_code == 422
    assert upload(client, waiting, proof=receipt()).status_code == 422
    assert upload(client, waiting, name=None, proof=receipt()).status_code == 422

    changed = upload(client, waiting).json()
    assert changed["status"] == "In review"
    assert changed["id"] == case["id"] and changed["created"] == case["created"]
    assert changed["invoice"] == case["invoice"]
    assert changed["finding"]["part"] == "AAR-FL-01"
    assert all(c["passed"] for c in changed["finding"]["checks"])
    assert changed["events"][:-1] == waiting["events"]
    assert changed["previous_photos"][0]["photo"] == case["photo"]
    assert units(client) == initial

    previous = f"/api/cases/{case['id']}/photos/{waiting['version']}"
    result = client.get(previous)
    assert result.content == clean_image(photo("sofa")[1])
    assert result.headers["cache-control"] == "no-store"
    assert client.get(f"/api/cases/{case['id']}/files/photo").content == clean_image(
        photo("snapped")[1]
    )
    assert client.get(f"/api/cases/99/photos/{waiting['version']}").status_code == 404
    assert action(client, changed, "approve").status_code == 200
    assert action(client, changed, "approve").status_code == 409
    assert upload(client, changed).status_code == 409
    assert units(client) == initial - 1
    return previous


def test_corrected_evidence_persists_after_restart(client, demo):
    archived = check_follow_up(client)
    with TestClient(demo) as reopened:
        assert reopened.get(archived).content == clean_image(photo("sofa")[1])
        assert reopened.get("/api/workspace").json()["cases"][0]["status"] == "Approved"


@pytest.mark.skipif(not vision.ready(), reason="Install CLIP for the real photo follow-up")
def test_actual_sofa_to_chair_with_local_model(demo):
    with TestClient(demo) as client:
        check_follow_up(client)


@pytest.mark.parametrize(
    "changes",
    [
        {"proof": receipt(age=366)},
        {"proof": receipt(order="OTHER-123")},
        {"text": "The chair broke when I dropped it."},
        {"text": "One washer was missing from the packet."},
        {"text": "My front leg is fine but my back leg is broken."},
        {"text": "My front leg cracked after a fall and I got hurt."},
        {"image": "snapped"},
    ],
)
def test_separate_blockers_cannot_be_bypassed_with_a_photo(client, changes):
    case = create(client, **changes)
    assert not case["finding"]["photo_request"]
    assert action(client, case, "request_photo").status_code == 409


def test_second_mismatch_does_not_erase_first_or_bypass_review(client):
    case = create(client)
    first = action(client, case, "request_photo").json()
    new = upload(client, first, "shoe").json()
    assert new["status"] == "Escalated"
    assert action(client, new, "approve").status_code == 409
    second = action(client, new, "request_photo").json()
    assert upload(client, second, "sofa").status_code == 422
    changed = upload(client, second).json()
    assert [p["version"] for p in changed["previous_photos"]] == [
        first["version"],
        second["version"],
    ]


def test_manual_escalation_ends_the_request(client):
    case = create(client)
    waiting = action(client, case, "request_photo").json()
    stopped = action(client, waiting, "escalate", "Customer disputes this order.").json()
    assert action(client, stopped, "request_photo").status_code == 409
    assert upload(client, stopped).status_code == 409


def test_follow_up_uses_report_date_even_after_coverage_ends(client, monkeypatch):
    # Keep the receipt and report on the same UTC day, even across midnight.
    reported = datetime(2026, 12, 28, 23, 59, tzinfo=UTC)
    monkeypatch.setattr(store, "now", lambda: reported)
    case = create(client, proof=receipt(age=365))
    waiting = action(client, case, "request_photo").json()
    later = datetime.fromisoformat(case["created"]) + timedelta(days=4)
    monkeypatch.setattr(store, "now", lambda: later)
    updated = upload(client, waiting).json()
    assert updated["status"] == "In review"
    assert updated["events"][-1]["at"] == later.isoformat()


def test_follow_up_checks_current_stock(client, tmp_path):
    waiting = action(client, create(client), "request_photo").json()
    with store.connection(tmp_path / "claims.db") as db:
        db.execute("UPDATE inventory SET units=0 WHERE sku='AAR-FL-01'")
    updated = upload(client, waiting).json()
    assert updated["status"] == "Escalated"
    assert updated["finding"]["reasons"] == ["The compatible part is out of stock."]
    assert action(client, updated, "approve").status_code == 409
    assert action(client, updated, "request_photo").status_code == 409


def test_offline_analysis_needs_a_specialist(client, monkeypatch):
    monkeypatch.setattr(store, "inspect_photo", lambda *_: Photo(result="unavailable"))
    case = create(client)
    assert case["status"] == "Escalated"
    assert action(client, case, "request_photo").status_code == 409


def test_old_approval_for_leg_cap_is_rechecked(client, tmp_path):
    initial = units(client, "SOL-LG-01")
    case = client.post(
        "/api/cases",
        data={**CLAIM, "product": "SOL-07", "complaint": "The table leg has cracked."},
        files={"invoice": receipt(product="SOL-07"), "photo": photo("snapped")},
    ).json()
    assert case["status"] == "In review"
    with store.connection(tmp_path / "claims.db") as db:
        record = store.get_case(db, case["id"])
        record["checks_version"] = 2
        record["complaint"] = "The plastic cap on the table leg has cracked."
        store.save_case(db, case["id"], record)
    assert action(client, case, "approve").status_code == 409
    assert units(client, "SOL-LG-01") == initial


def test_concurrent_corrections_preserve_one_original(client):
    waiting = action(client, create(client), "request_photo").json()
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: upload(client, waiting), range(2)))
    assert sorted(r.status_code for r in results) == [200, 409]
    saved = client.get("/api/workspace").json()["cases"][0]
    assert len(saved["previous_photos"]) == 1
