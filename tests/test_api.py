from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from server import vision
from server.invoice import clean_image
from server.main import create_app

FORM = {"customer": "Ananya S", "product": "LYN-02", "complaint": "The assembly kit is missing."}


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.delenv("RESOLVEIQ_DRAFT_MODEL", raising=False)
    with TestClient(create_app(tmp_path / "test.db", seed=False)) as test:
        yield test


def create(client, order="ORD-042"):
    invoice = f"Order: {order}\nSKU: LYN-02\nDate: {datetime.now(UTC).date()}"
    response = client.post(
        "/api/cases", data={**FORM, "order": order}, files={"invoice": ("bill.txt", invoice)}
    )
    assert response.status_code == 201
    return response.json()


def act(client, case, action, note=""):
    return client.post(
        f"/api/cases/{case['id']}/actions",
        json={"action": action, "version": case["version"], "note": note},
    )


def remaining(client):
    return client.get("/api/workspace").json()["inventory"]["LYN-HW-01"]


def test_approve_once_per_order(client):
    before = remaining(client)
    case = create(client)
    assert remaining(client) == before
    approved = act(client, case, "approve").json()
    assert approved["status"] == "Approved"
    assert "LYN-HW-01" in approved["events"][-1]["detail"]
    assert act(client, case, "approve").status_code == 409
    assert act(client, create(client), "approve").status_code == 409
    assert remaining(client) == before - 1


def test_last_part_is_reserved_only_once(client):
    for n in range(remaining(client) - 1):
        assert act(client, create(client, f"ORDER-{n}"), "approve").status_code == 200
    cases = [create(client, f"LAST-{n}") for n in range(2)]
    with ThreadPoolExecutor(max_workers=2) as pool:
        statuses = list(pool.map(lambda case: act(client, case, "approve").status_code, cases))
    assert sorted(statuses) == [200, 409]
    assert remaining(client) == 0
    assert create(client)["status"] == "Escalated"


def test_invalid_upload(client):
    for photo, status in [(b"oops", 422), (b"x" * (4 * 1024 * 1024 + 1), 413)]:
        response = client.post(
            "/api/cases", data={**FORM, "order": "O-123"}, files={"photo": ("photo.jpg", photo)}
        )
        assert response.status_code == status
    assert client.get("/api/workspace").json()["cases"] == []


def test_missing_proof_and_escalation(client):
    case = client.post("/api/cases", data={**FORM, "order": "O-123"}).json()
    assert case["status"] == "Needs info"
    assert act(client, case, "approve").status_code == 409
    waiting = act(client, case, "request").json()
    assert waiting["status"] == "Waiting"
    assert act(client, waiting, "escalate").status_code == 409
    escalated = act(client, waiting, "escalate", "Invoice lost").json()
    assert act(client, escalated, "approve").status_code == 409
    assert act(client, escalated, "close", "Handled by supervisor").json()["status"] == "Closed"


def test_edit_is_audited_and_persisted(tmp_path):
    path = tmp_path / "workspace.db"
    with TestClient(create_app(path, seed=False)) as client:
        case = create(client)
        assert act(client, case, "save_reply", "Please confirm the address.").status_code == 200
        assert act(client, case, "approve").status_code == 409
    with TestClient(create_app(path, seed=False)) as client:
        saved = client.get("/api/workspace").json()["cases"][0]
        assert saved["reply"] == "Please confirm the address."
        assert saved["events"][-1]["title"] == "Reply edited"
        assert client.get("/api/cases/1/files/invoice").content.startswith(b"Order:")


@pytest.mark.skipif(not vision.ready(), reason="Run python -m server.download for local CLIP")
def test_clip_flags_the_split_but_not_the_chair():
    folder = Path(__file__).parents[1] / "web/public/products"
    assert (
        vision.inspect_photo(clean_image((folder / "split.webp").read_bytes())).result == "damage"
    )
    assert (
        vision.inspect_photo(clean_image((folder / "chair.webp").read_bytes())).result == "unclear"
    )


def test_followup_preserves_case_and_checks_version(client):
    case = client.post("/api/cases", data={**FORM, "order": "ORD-119"}).json()
    waiting = act(client, case, "request").json()
    path = f"/api/cases/{case['id']}/evidence"
    bill = f"Order ID: ORD-119\nSKU: LYN-02\nDate: {case['created'][:10]}"
    files = {"invoice": ("bill.txt", bill)}
    assert client.post(path, data={"version": 1}, files=files).status_code == 409
    assert client.post(path, data={"version": waiting["version"]}).status_code == 422
    result = client.post(path, data={"version": waiting["version"]}, files=files).json()
    assert result["status"] == "In review"
    assert result["id"] == case["id"]
    assert result["events"][:-1] == waiting["events"]
    assert "invoice" in result["events"][-1]["detail"]
    approved = act(client, result, "approve").json()
    assert client.post(path, data={"version": approved["version"]}, files=files).status_code == 409
