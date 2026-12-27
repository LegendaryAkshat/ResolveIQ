"""Copy a consistent SQLite snapshot into a new, empty PostgreSQL workspace."""

import argparse
import os
import sqlite3
from contextlib import closing
from pathlib import Path

from .database import begin_write, connection, create_tables

TABLES = {
    "inventory": "sku, units",
    "cases": "id, record, photo, invoice",
    "previous_photos": "case_id, version, photo",
    "reservations": "order_id, sku, case_id",
    "stock_receipts": "reference, sku, quantity, received_at, case_id",
}


def migrate(source: Path, destination: str) -> dict[str, int]:
    if not isinstance(destination, str) or not destination.startswith(
        ("postgresql://", "postgres://")
    ):
        raise ValueError("Set DATABASE_URL to a new PostgreSQL database.")
    uri = source.resolve(strict=True).as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as old, connection(destination) as new:
        old.execute("BEGIN")
        begin_write(new)
        create_tables(new)
        for table in TABLES:
            if new.execute(f"SELECT 1 FROM {table} LIMIT 1").fetchone():
                raise ValueError("Destination already contains workspace data. Nothing imported.")
        totals = {}
        for table, columns in TABLES.items():
            rows = old.execute(f"SELECT {columns} FROM {table}")
            params = ", ".join("?" for _ in rows.description)
            new.executemany(f"INSERT INTO {table} ({columns}) VALUES ({params})", rows)
            count = new.execute(f"SELECT COUNT(*) AS n FROM {table}").fetchone()["n"]
            if count != old.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]:
                raise ValueError(f"Row count mismatch in {table}. Nothing imported.")
            totals[table] = count
        new.execute("""SELECT setval(pg_get_serial_sequence('cases', 'id'),
                           COALESCE(MAX(id), 1), MAX(id) IS NOT NULL) FROM cases""")
    return totals


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    print(migrate(parser.parse_args().source, os.getenv("DATABASE_URL", "")))
