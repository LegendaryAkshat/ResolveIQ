import os
import sqlite3

import pytest

from server import store
from server.backup import backup
from server.migrate import TABLES, migrate
from tests import test_api as claims
from tests.client import TestClient, create_app
from tests.postgres import isolated_postgres

pytestmark = pytest.mark.skipif(
    not os.getenv("RESOLVEIQ_TEST_POSTGRES"), reason="PostgreSQL integration"
)


@pytest.fixture
def source(tmp_path):
    path = tmp_path / "archive.sqlite3"
    with TestClient(create_app(path, seed=False)) as session:
        case = claims.create(session, "MIG-001")
        assert claims.act(session, case, "approve").status_code == 200
    with store.connection(path) as db:
        db.execute("UPDATE cases SET photo=? WHERE id=1", (b"\x00photo\xff",))
        db.execute("INSERT INTO previous_photos VALUES(1,1,?)", (b"archived\x00",))
        db.execute(
            "INSERT INTO stock_receipts VALUES('ABC','LYN-HW-01',1,?,1)", (store.now().isoformat(),)
        )
        db.execute("INSERT INTO sessions VALUES('old','demo','stamp',9999999999)")
    return path


def test_import_preserves_rows_files_and_next_id_without_sessions(source):
    original = source.read_bytes()
    with isolated_postgres() as url:
        migrate(source, url)
        with pytest.raises(ValueError, match="already contains"):
            migrate(source, url)
        with store.connection(source) as before, store.connection(url) as after:
            for table, columns in TABLES.items():
                sql = f"SELECT {columns} FROM {table} ORDER BY 1,2"
                assert [dict(row) for row in before.execute(sql)] == list(after.execute(sql))
            assert not after.execute("SELECT * FROM sessions").fetchone()
        with TestClient(create_app(url, seed=True)) as app:
            assert claims.create(app, "MIG-002")["id"] == 2
            assert app.get("/api/cases/1/photos/1").content == b"archived\x00"
    assert source.read_bytes() == original


def test_postgres_backup_round_trip(source, tmp_path):
    archive = tmp_path / "snapshot.sqlite3"
    with isolated_postgres() as live, isolated_postgres() as restored:
        expected = migrate(source, live)
        with store.connection(live) as db:
            db.execute("INSERT INTO sessions VALUES('test','agent','stamp',9999999999)")
            db.execute("INSERT INTO login_attempts VALUES('agent',1,1)")
        assert backup(live, archive) == expected
        with pytest.raises(FileExistsError):
            backup(live, archive)
        assert migrate(archive, restored) == expected
        with (
            store.connection(live) as before,
            store.connection(restored) as after,
            store.connection(archive) as saved,
        ):
            for name, columns in TABLES.items():
                query = f"SELECT {columns} FROM {name} ORDER BY 1,2"
                assert list(before.execute(query)) == list(after.execute(query))
            for table in ("sessions", "login_attempts"):
                assert not saved.execute(f"SELECT * FROM {table}").fetchone()
                assert not after.execute(f"SELECT * FROM {table}").fetchone()
        with pytest.raises(ValueError):
            migrate(archive, live)


def test_incomplete_archive_rolls_back_entire_import(source):
    with store.connection(source) as db:
        db.execute("ALTER TABLE stock_receipts RENAME TO unfinished")
    with isolated_postgres() as url:
        with pytest.raises(sqlite3.OperationalError):
            migrate(source, url)
        with store.connection(url) as db:
            assert db.execute("SELECT to_regclass('cases') AS name").fetchone()["name"] is None
        with store.connection(source) as db:
            db.execute("ALTER TABLE unfinished RENAME TO stock_receipts")
        assert migrate(source, url)["cases"] == 1
