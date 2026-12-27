"""Start Playwright with isolated storage and disposable accounts."""

import os
from pathlib import Path
from tempfile import TemporaryDirectory

import uvicorn

from server.accounts import Account, hasher
from server.main import create_app

from .postgres import isolated_postgres


def serve(path: Path | str):
    accounts = {
        role: Account(role=role, password_hash=hasher.hash("playwright-" + role))
        for role in ("agent", "viewer", "manager")
    }
    uvicorn.run(create_app(path, accounts=accounts, local_http=True), host="127.0.0.1", port=8107)


if __name__ == "__main__":
    if os.getenv("RESOLVEIQ_TEST_POSTGRES"):
        with isolated_postgres() as url:
            serve(url)
    else:
        with TemporaryDirectory() as directory:
            serve(Path(directory) / "workspace.sqlite3")
