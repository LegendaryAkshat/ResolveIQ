"""Hosted credentials and model lifetimes."""

from concurrent.futures import ThreadPoolExecutor
from threading import Event

import pytest

from server import accounts, main, runtime


def test_docker_secrets_require_hosted_mode(tmp_path, monkeypatch):
    monkeypatch.setattr(runtime, "SECRETS", tmp_path)
    monkeypatch.delenv("RESOLVEIQ_USERS", raising=False)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("RENDER", raising=False)
    accounts.provision(tmp_path / "RESOLVEIQ_USERS", "tech", "agent")
    url = "postgresql://test.example/db?sslmode=require"
    (tmp_path / "DATABASE_URL").write_text(url + "\n", "utf8")
    assert runtime.secret("DATABASE_URL") is None
    monkeypatch.setenv("RENDER", "true")
    assert main.configured_database() == url
    assert accounts.load_accounts()["tech"].role == "agent"
    monkeypatch.setenv("DATABASE_URL", "postgres://test.example/other")
    assert main.configured_database().endswith("/other")
    monkeypatch.setenv("DATABASE_URL", "")
    with pytest.raises(ValueError):
        main.configured_database()


def test_small_host_releases_models_even_after_failure(monkeypatch):
    released = []
    monkeypatch.setenv("RESOLVEIQ_LOW_MEMORY", "1")
    with pytest.raises(RuntimeError), runtime.memory_slot(lambda: released.append("first")):
        raise RuntimeError("Image failed to decode")
    with runtime.memory_slot(lambda: released.append("second")):
        assert released == ["first"]
    monkeypatch.delenv("RESOLVEIQ_LOW_MEMORY")
    with runtime.memory_slot(lambda: released.append("cached")):
        pass
    assert released == ["first", "second"]


def test_small_host_serializes_model_work(monkeypatch):
    monkeypatch.setenv("RESOLVEIQ_LOW_MEMORY", "1")
    ready, entered = Event(), Event()

    def second_request():
        ready.set()
        with runtime.memory_slot():
            entered.set()

    with ThreadPoolExecutor(max_workers=1) as pool:
        with runtime.memory_slot():
            request = pool.submit(second_request)
            assert ready.wait(2)
            assert not entered.is_set()
        request.result(timeout=2)
        assert entered.is_set()
