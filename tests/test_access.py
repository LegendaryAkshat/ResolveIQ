"""Exercise the actual cookie and role boundary on both database engines."""

import os
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

from server import auth, store
from server.accounts import Account, hasher, load_accounts, provision
from server.main import configured_database, create_app
from tests import test_api as claims
from tests import test_communication as contact
from tests import test_resolutions as plans
from tests import test_supply as supply
from tests.postgres import isolated_postgres

HEADER = {"X-ResolveIQ": "workspace"}
FORGED = {"X-Manager-Code": "past-code", "X-Test-Role": "manager", "X-Role": "manager"}
ROLES = {"india": "agent", "alex": "manager", "robin": "viewer"}


@pytest.fixture(scope="module")
def accounts():
    return {
        name: Account(role=role, password_hash=hasher.hash("pw-" + name))
        for name, role in ROLES.items()
    }


@pytest.fixture(params=["sqlite", "postgres"])
def database(request, tmp_path):
    if request.param == "sqlite":
        yield tmp_path / "workspace.db"
    else:
        if not os.getenv("RESOLVEIQ_TEST_POSTGRES"):
            pytest.skip("Configure RESOLVEIQ_TEST_POSTGRES to run PostgreSQL integration tests.")
        with isolated_postgres() as url:
            yield url


@pytest.fixture
def client(database, accounts, monkeypatch):
    monkeypatch.setenv("RESOLVEIQ_MANAGER_CODE", "past-code")
    monkeypatch.delenv("RESOLVEIQ_DRAFT_MODEL", raising=False)
    with TestClient(
        create_app(database, seed=False, accounts=accounts),
        base_url="https://testserver",
        headers=HEADER,
    ) as session:
        yield session


def login(client, name):
    result = client.post("/api/auth/login", json={"username": name, "password": "pw-" + name})
    assert result.status_code == 200, result.text
    assert result.json() == {"username": name, "role": ROLES[name]}
    return result


def test_public_demo_can_only_check_workspace_readiness(client):
    origin = "https://legendaryakshat.github.io"
    headers = {"Origin": origin}
    ready = client.get("/api/health", headers=headers)
    assert ready.headers["access-control-allow-origin"] == origin
    assert "access-control-allow-credentials" not in ready.headers
    assert ready.headers["cache-control"] == "no-store"
    for path in ["/api/auth/session", "/api/workspace"]:
        response = client.get(path, headers=headers)
        assert "access-control-allow-origin" not in response.headers


def test_anonymous_cannot_read_or_write(client):
    assert client.get("/api/health").json() == {"status": "ok"}
    assert client.get("/api/auth/session").json() is None
    for path in ["workspace", "cases/1/files/invoice", "cases/1/photos/1", "catalog/images/test"]:
        assert client.get("/api/" + path, headers=FORGED).status_code == 401
    for path in [
        "cases",
        "lab/run",
        "knowledge",
        "cases/1/actions",
        "cases/1/assistant",
        "cases/1/evidence",
    ]:
        assert client.post("/api/" + path, json={}, headers=FORGED).status_code == 401


def test_cookie_renewal_rotation_and_logout(client, database):
    result = login(client, "alex")
    assert result.headers["cache-control"] == "no-store"
    cookie = result.headers["set-cookie"].lower()
    for flag in ["httponly", "secure", "samesite=strict", "max-age=28800"]:
        assert flag in cookie
    first = client.cookies[auth.COOKIE]
    with store.connection(database) as db:
        assert db.execute("SELECT digest FROM sessions").fetchone()["digest"] == auth.digest(first)
    login(client, "india")
    second = client.cookies[auth.COOKIE]
    assert second != first
    assert client.get("/api/workspace").json()["manager_enabled"] is False
    for _ in range(2):
        assert client.post("/api/auth/logout").status_code == 200
    for token in [first, second, "not-a-token"]:
        client.cookies.set(auth.COOKIE, token)
        assert client.get("/api/workspace").status_code == 401


def test_demotion_removal_and_expiry(client, database):
    login(client, "alex")
    original = client.app.state.accounts
    try:
        for change in [{"role": "agent"}, {"password_hash": hasher.hash("replacement")}]:
            client.app.state.accounts = {
                **original,
                "alex": original["alex"].model_copy(update=change),
            }
            assert client.get("/api/workspace").status_code == 401
        client.app.state.accounts = {}
        assert client.get("/api/workspace").status_code == 401
    finally:
        client.app.state.accounts = original
    with store.connection(database) as db:
        db.execute("UPDATE sessions SET expires_at=0")
    assert client.get("/api/workspace").status_code == 401


def test_csrf_wrong_origin_missing_header_and_validation(client):
    path = "/api/auth/login"
    credentials = {"username": "india", "password": "pw-india"}
    for origin in ["https://other.example", "http://testserver", "null"]:
        assert client.post(path, json=credentials, headers={"Origin": origin}).status_code == 403
    malformed = client.post(path, json={"password": "private-test-value"})
    assert malformed.status_code == 422 and "private-test-value" not in malformed.text
    login(client, "india")
    del client.headers["X-ResolveIQ"]
    for route in [path, "/api/auth/logout", "/api/cases"]:
        assert client.post(route, json=credentials).status_code == 403
    assert client.get("/api/workspace").status_code == 200


def test_generic_login_failure_and_rate_limit(client, database):
    def fail(name):
        return client.post("/api/auth/login", json={"username": name, "password": "bad"})

    missing = fail("missing")
    assert missing.status_code == 401
    for _ in range(5):
        assert fail("India").json() == missing.json()
    assert fail("india").status_code == 429
    login(client, "robin")
    with store.connection(database) as db:
        db.execute("UPDATE login_attempts SET until_at=0")
    login(client, "india")


def test_read_only_allows_queries_but_no_mutations(client):
    login(client, "india")
    case = claims.create(client, "AUTH-201")
    assert case["events"][0]["actor"] == "india"
    login(client, "robin")
    before = client.get("/api/workspace").json()
    assert client.get("/api/cases/1/files/invoice").status_code == 200
    assert (
        contact.post(client, case, "assistant", question="Which part is missing?").status_code
        == 200
    )
    assert (
        client.post("/api/knowledge", json={"question": "Is the warranty active?"}).status_code
        == 200
    )
    for route in [
        "cases",
        "invoices/extract",
        "lab/photo",
        "lab/run",
        "cases/1/actions",
        "cases/1/contact",
        "cases/1/plan",
        "cases/1/supplier",
        "cases/1/evidence",
        "cases/1/compose",
    ]:
        assert client.post("/api/" + route, json={}, headers=FORGED).status_code == 403
    assert before == client.get("/api/workspace").json()


def test_role_enforcement_across_proposals_and_receipts(client):
    login(client, "india")
    pending = plans.propose(client, plans.claim(client, "AUTH-310"))
    source = plans.decide(client, plans.claim(client, "AUTH-311"), "source").json()
    original = plans.stock(client)
    for decision in ("approve", "decline"):
        assert plans.decide(client, pending, decision, headers=FORGED).status_code == 403
    assert supply.receive(client, source).status_code == 403
    assert original == plans.stock(client)
    login(client, "alex")
    result = plans.decide(client, pending, "approve")
    assert result.status_code == 200, result.text
    assert result.json()["events"][-1]["actor"] == "alex"
    assert supply.receive(client, source).status_code == 200
    assert supply.receive(client, source).status_code == 409


def test_safety_review_requires_manager(client):
    login(client, "india")
    case = claims.create(client, "AUTH-401")
    safety = contact.post(
        client, case, action="incoming", channel="Chat", text="I fell and was hurt."
    ).json()
    payload = {"action": "reviewed", "note": "Reviewed with the safety lead."}
    assert contact.post(client, safety, headers=FORGED, **payload).status_code == 403
    login(client, "alex")
    assert contact.post(client, safety, **payload).status_code == 200


def test_concurrent_reservations_are_atomic(client):
    login(client, "india")
    before = claims.remaining(client)
    cases = [claims.create(client, "AUTH-510") for _ in range(2)]
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(
            pool.map(lambda case: claims.act(client, case, "approve").status_code, cases)
        )
    assert sorted(results) == [200, 409]
    assert claims.remaining(client) == before - 1


def test_provision_and_rotate_do_not_save_plaintext(tmp_path, monkeypatch):
    path = tmp_path / "accounts.json"
    password = provision(path, "tina", "agent")
    assert password not in path.read_text()
    with pytest.raises(ValueError):
        provision(path, "tina", "manager")
    updated = provision(path, "tina", "manager", rotate=True)
    monkeypatch.setenv("RESOLVEIQ_USERS", path.read_text())
    account = load_accounts()["tina"]
    assert account.role == "manager" and hasher.verify(account.password_hash, updated)
    assert updated != password


@pytest.mark.parametrize(
    "raw", ["{}", '{"test":{"role":"admin","password_hash":"abc"}}', "bad data"]
)
def test_misconfiguration_fails_closed(monkeypatch, raw):
    monkeypatch.setenv("RESOLVEIQ_USERS", raw)
    with pytest.raises(ValueError):
        load_accounts()
    monkeypatch.setenv("RENDER", "true")
    monkeypatch.delenv("DATABASE_URL", raising=False)
    with pytest.raises(ValueError):
        configured_database()


def test_local_http_rejects_public_hosts(tmp_path, accounts):
    with TestClient(
        create_app(tmp_path / "demo.db", accounts=accounts, local_http=True, seed=False),
        base_url="http://localhost",
        headers=HEADER,
    ) as client:
        assert client.get("/api/health", headers={"host": "public.example"}).status_code == 403
        login(client, "india")
        assert client.get("/api/workspace").status_code == 200
