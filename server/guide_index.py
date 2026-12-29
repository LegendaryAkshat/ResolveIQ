"""Versioned pgvector index of public guides. Provision explicitly, never during startup."""

import argparse
import hashlib
import json
import os

import numpy as np
import psycopg
from psycopg import sql

from .database import Postgres, connection
from .download import MINILM


def version(passages: dict[str, str]) -> str:
    payload = json.dumps([MINILM, passages], sort_keys=True)
    return hashlib.sha256(payload.encode()).hexdigest()


def vector(values: np.ndarray) -> str:
    return json.dumps(values.tolist(), allow_nan=False)


def install(url: str, passages: dict[str, str], embeddings: np.ndarray, reader: str | None) -> None:
    """Publish a complete revision atomically. Older releases can keep reading their rows."""
    revision = version(passages)
    rows = [(revision, ref, vector(v)) for ref, v in zip(passages, embeddings, strict=True)]
    with connection(url) as db:
        assert isinstance(db, Postgres)
        with db.db.transaction():
            db.execute("CREATE EXTENSION IF NOT EXISTS vector WITH SCHEMA public")
            db.execute("""
                CREATE TABLE IF NOT EXISTS resolveiq_guides (
                    revision text NOT NULL,
                    ref text NOT NULL,
                    embedding public.vector(384) NOT NULL,
                    PRIMARY KEY (revision, ref)
                )""")
            db.executemany(
                """INSERT INTO resolveiq_guides (revision, ref, embedding)
                   VALUES (?, ?, ?::public.vector)
                   ON CONFLICT (revision, ref) DO UPDATE SET embedding = excluded.embedding""",
                rows,
            )
            if reader:
                db.db.execute(
                    sql.SQL("GRANT SELECT ON resolveiq_guides TO {}").format(sql.Identifier(reader))
                )


def search(url: str, passages: dict[str, str], query: np.ndarray) -> dict[str, float] | None:
    """Only the embedding goes to Postgres. Missing or incomplete indexes use local search."""
    try:
        with connection(url) as db:
            if not db.execute("SELECT to_regclass('resolveiq_guides') AS name").fetchone()["name"]:
                return None
            rows = db.execute(
                """SELECT ref, 1 - (embedding OPERATOR(public.<=>) ?::public.vector) AS score
                   FROM resolveiq_guides WHERE revision = ?""",
                (vector(query), version(passages)),
            ).fetchall()
    except psycopg.Error:
        return None
    matches = {row["ref"]: row["score"] for row in rows}
    if matches.keys() != passages.keys() or not all(np.isfinite(s) for s in matches.values()):
        return None
    return matches


def main() -> None:
    from .retrieval import PASSAGES, passage_vectors, ready

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reader", help="Grant an existing workspace role read-only index access")
    args = parser.parse_args()
    url = os.environ.get("RESOLVEIQ_INDEX_DATABASE")
    if not url or not ready():
        parser.error("Set RESOLVEIQ_INDEX_DATABASE and install the pinned MiniLM model first.")
    embeddings = passage_vectors()
    install(url, PASSAGES, embeddings, args.reader)
    scores = search(url, PASSAGES, embeddings[0])
    if not scores or scores[next(iter(PASSAGES))] < 0.999:
        raise SystemExit("Guide index verification failed.")
    print(f"Verified {len(scores)} guide and policy embeddings.")


if __name__ == "__main__":
    main()
