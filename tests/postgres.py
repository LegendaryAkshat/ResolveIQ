"""Each integration run owns one schema in the configured test database."""

import os
from collections.abc import Iterator
from contextlib import contextmanager
from uuid import uuid4

import psycopg
from psycopg import sql


@contextmanager
def isolated_postgres() -> Iterator[str]:
    url = os.environ["RESOLVEIQ_TEST_POSTGRES"]
    name = "test_" + uuid4().hex
    schema = sql.Identifier(name)
    with psycopg.connect(url, autocommit=True) as db:
        db.execute(sql.SQL("CREATE SCHEMA {}").format(schema))
        try:
            separator = "&" if "?" in url else "?"
            yield f"{url}{separator}options=-csearch_path%3D{name}"
        finally:
            db.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(schema))
