"""Export business records to an exclusive SQLite archive, omitting session data."""

import argparse
import os
from pathlib import Path

from .database import begin_snapshot, connection, create_tables
from .migrate import TABLES


def backup(source: str, target: Path) -> dict[str, int]:
    if not source.startswith(("postgresql://", "postgres://")):
        raise ValueError("Set DATABASE_URL to the PostgreSQL workspace.")
    totals = {}
    with connection(source) as db:
        begin_snapshot(db)
        # Refuse to overwrite a previous snapshot. Only clean up a file we created.
        target.touch(mode=0o600, exist_ok=False)
        try:
            with connection(target) as archive:
                create_tables(archive)
                for name, columns in TABLES.items():
                    rows = db.execute(f"SELECT {columns} FROM {name}")
                    params = ", ".join("?" for _ in rows.description)
                    archive.executemany(
                        f"INSERT INTO {name} ({columns}) VALUES ({params})",
                        (tuple(row.values()) for row in rows),
                    )
                    totals[name] = archive.execute(f"SELECT COUNT(*) FROM {name}").fetchone()[0]
                    if (
                        totals[name]
                        != db.execute(f"SELECT COUNT(*) AS n FROM {name}").fetchone()["n"]
                    ):
                        raise ValueError(f"Backup count mismatch in {name}.")
                if archive.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                    raise ValueError("Archive integrity check failed.")
        except BaseException:
            target.unlink(missing_ok=True)
            raise
    return totals


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("target", type=Path)
    print(backup(os.getenv("DATABASE_URL", ""), parser.parse_args().target))
