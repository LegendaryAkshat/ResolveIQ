"""Inject principals for domain tests. Session tests use the real login flow."""

from pathlib import Path

from fastapi import Request
from fastapi.testclient import TestClient as FastAPIClient

from server import auth, main
from server.accounts import Account, hasher

ACCOUNT = Account(role="agent", password_hash=hasher.hash("isolated-test-fixture"))


def principal(request: Request) -> auth.User:
    role = "manager" if request.headers.get("x-test-role") == "manager" else "agent"
    return auth.User(username=role, role=role)


def create_app(path: Path, *, seed=True):
    app = main.create_app(path, seed=seed, accounts={"agent": ACCOUNT})
    app.dependency_overrides[auth.current_user] = principal
    return app


class TestClient(FastAPIClient):
    __test__ = False

    def __init__(self, app):
        super().__init__(app, headers={"X-ResolveIQ": "workspace"})
