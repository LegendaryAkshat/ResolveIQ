import json
import os

import numpy as np
import pytest
from langsmith.run_trees import RunTree

from server import guide_index, retrieval
from server.database import connection
from server.knowledge import guide_search
from server.models import KnowledgeQuery
from tests.postgres import isolated_postgres
from training.trace_demo import FIELDS, PROJECT, publish, trace_scenario


def test_synthetic_trace_omits_case_data(monkeypatch):
    def no_upload(*args, **kwargs):
        pytest.fail("local run tried to upload")

    monkeypatch.setattr(RunTree, "post", no_upload)
    run = trace_scenario("no-photo")
    record = json.loads(run.model_dump_json(include=FIELDS))
    assert record["dotted_order"].endswith(record["id"])
    assert record["inputs"] == {"scenario": "no-photo"}
    assert set(record["outputs"]) == {"outcome", "source_count", "conflict_count", "timings_ms"}
    assert record["outputs"]["timings_ms"]
    assert "ORD-" not in str(record)
    with pytest.raises(ValueError):
        trace_scenario("customer-case")


def test_publish_uses_only_exported_fields_and_selected_profile():
    from unittest.mock import patch

    run = trace_scenario("no-photo")
    run.extra["metadata"] = {"private": "do not export"}
    with patch("training.trace_demo.Client", autospec=True) as client:
        publish([run], "test-profile")
    client.assert_called_once_with(
        profile="test-profile",
        prefer_profile_auth=True,
        hide_metadata=True,
        omit_traced_runtime_info=True,
        auto_batch_tracing=False,
    )
    client.return_value.create_run.assert_called_once_with(
        project_name=PROJECT, **run.model_dump(include=FIELDS)
    )


def test_search_keeps_customer_text_out_of_tracing(tmp_path, monkeypatch):
    from langsmith import get_tracing_context

    def lookup(question, product, *, database):
        assert get_tracing_context()["enabled"] is False
        assert database == tmp_path / "workspace.db"
        assert (question, product) == ("seat cushion", "NOL-03")
        return [], "Keyword search"

    monkeypatch.setattr("server.knowledge.retrieve", lookup)
    answer = guide_search(tmp_path / "workspace.db")(
        KnowledgeQuery(question="seat cushion", product="NOL-03")
    )
    assert answer == {"sources": [], "method": "Keyword search"}


def test_database_outage_keeps_minilm_search(monkeypatch):
    def unavailable(*args, **kwargs):
        raise guide_index.psycopg.OperationalError()

    monkeypatch.setattr(guide_index, "connection", unavailable)
    monkeypatch.setattr(retrieval, "ready", lambda: True)
    monkeypatch.setattr(retrieval, "embed", lambda _: np.ones((1, 384)))
    monkeypatch.setattr(
        retrieval, "passage_vectors", lambda: np.zeros((len(retrieval.SOURCES), 384))
    )
    result = guide_search("postgresql://offline")(
        KnowledgeQuery(question="seat cushion", product="NOL-03")
    )
    assert result["method"] == "MiniLM + keywords"
    assert result["sources"][0].ref == "NOL-SC-01"


@pytest.mark.skipif(not os.getenv("RESOLVEIQ_TEST_POSTGRES"), reason="PostgreSQL integration")
def test_pgvector_matches_local_and_ignores_partial_or_old_indexes(monkeypatch):
    passages = retrieval.PASSAGES
    matrix = np.eye(len(passages), 384)
    query = matrix[list(passages).index("NOL-SC-01")]
    monkeypatch.setattr(retrieval, "ready", lambda: True)
    monkeypatch.setattr(retrieval, "embed", lambda _: query[None, :])
    monkeypatch.setattr(retrieval, "passage_vectors", lambda: matrix)
    with isolated_postgres() as url:
        search = guide_search(url)
        request = KnowledgeQuery(question="upholstery", product="NOL-03")
        local = search(request)
        assert local["method"] == "MiniLM + keywords"
        assert local["sources"][0].ref == "NOL-SC-01"
        with connection(url) as db:
            if not db.execute(
                "SELECT 1 FROM pg_available_extensions WHERE name='vector'"
            ).fetchone():
                if os.getenv("CI"):
                    pytest.fail("CI requires the pgvector image")
                pytest.skip("pgvector not installed on this test server")
        guide_index.install(url, passages, matrix, None)
        guide_index.install(url, passages, matrix, None)
        answer = search(request)
        assert answer["method"] == "MiniLM + keywords (pgvector)"
        assert answer["sources"] == local["sources"]
        assert guide_index.search(url, passages | {"new": "update"}, query) is None
        with connection(url) as db:
            db.execute("DELETE FROM resolveiq_guides WHERE ref = ?", ("NOL-SC-01",))
        assert search(request) == local
