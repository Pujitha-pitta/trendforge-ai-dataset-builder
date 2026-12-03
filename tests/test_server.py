"""Tests for the FastAPI layer. Collectors and AI are faked; history and output use tmp_path."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

import history
import server
import trendforge


def _rows(stars: list[int]) -> list[dict]:
    return [
        {"id": f"r{i}", "title": f"Repo {i}", "url": f"https://example.com/{i}", "stars": value, "created_at": "2025-01-01", "source": "GitHub"}
        for i, value in enumerate(stars)
    ]


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(history, "HISTORY_DB", tmp_path / "history.db")
    monkeypatch.setattr(trendforge, "OUTPUT", tmp_path / "output")
    server._cache.clear()
    calls = []
    state = {"stars": [10, 20, 30], "at": "2026-01-01T00:00:00+00:00"}

    def fake_collect(source, count, **params):
        calls.append((source, count, params))
        info = {"providers": [], "duplicates_removed": 0, "fetched_at": state["at"]}
        return _rows(state["stars"]), f"{source} · {params['query']}", info

    monkeypatch.setattr(server, "collect_dataset", fake_collect)
    test_client = TestClient(server.app)
    test_client.calls = calls
    test_client.state = state
    return test_client


def test_config_lists_sources_and_hides_key_values(client, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "secret-value")
    body = client.get("/api/config").json()
    assert [s["name"] for s in body["sources"]] == list(trendforge.SOURCE_REGISTRY)
    gemini = next(p for p in body["providers"] if p["name"] == "Gemini")
    assert gemini["has_env_key"] is True
    assert "secret-value" not in str(body)


def test_collect_returns_rows_and_saves_snapshot(client):
    response = client.post("/api/collect", json={"source": "GitHub repositories", "count": 3, "query": "python"})
    assert response.status_code == 200
    body = response.json()
    assert len(body["rows"]) == 3
    assert body["label"] == "GitHub repositories · python"
    assert body["slug"] == "github"
    assert isinstance(body["snapshot_id"], int)
    assert len(history.list_snapshots()) == 1


def test_collect_uses_default_github_query_and_cache(client):
    payload = {"source": "GitHub repositories", "count": 3, "query": "  "}
    client.post("/api/collect", json=payload)
    client.post("/api/collect", json=payload)
    assert len(client.calls) == 1
    assert client.calls[0][2]["query"] == "stars:>100"
    client.post("/api/collect", json={**payload, "fresh": True})
    assert len(client.calls) == 2


def test_collect_without_history(client):
    body = client.post("/api/collect", json={"source": "GitHub repositories", "count": 3, "save_history": False}).json()
    assert body["snapshot_id"] is None
    assert history.list_snapshots().empty


def test_collect_rejects_bad_input(client):
    assert client.post("/api/collect", json={"source": "Nope", "count": 3}).status_code == 400
    assert client.post("/api/collect", json={"source": "Hacker News", "count": 0}).status_code == 422
    assert client.post("/api/collect", json={"source": "Hacker News", "count": trendforge.MAX_RECORDS + 1}).status_code == 422


def test_collect_reports_collector_failure(client, monkeypatch):
    def broken(*args, **kwargs):
        raise TimeoutError("slow")

    monkeypatch.setattr(server, "collect_dataset", broken)
    response = client.post("/api/collect", json={"source": "Hacker News", "count": 3})
    assert response.status_code == 502
    assert "Could not build the dataset" in response.json()["detail"]


def test_collect_uses_env_key_only_when_asked(client, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "env-key")
    seen = []

    def fake_enrich(rows, api_key, model, provider):
        seen.append((api_key, model, provider))
        return [{**row, "ai_topic": "Tools", "ai_summary": "A repo."} for row in rows], []

    monkeypatch.setattr(server, "enrich_with_ai", fake_enrich)
    base = {"source": "GitHub repositories", "count": 3, "save_history": False}
    client.post("/api/collect", json={**base, "ai": {"provider": "Gemini"}})
    assert seen == []
    body = client.post("/api/collect", json={**base, "ai": {"provider": "Gemini", "use_env_key": True}}).json()
    assert seen[0][0] == "env-key"
    assert body["rows"][0]["ai_topic"] == "Tools"
    assert "env-key" not in str(body)


def test_collect_keeps_data_when_ai_fails(client, monkeypatch):
    def failing(*args, **kwargs):
        raise RuntimeError("openai package missing")

    monkeypatch.setattr(server, "enrich_with_ai", failing)
    body = client.post(
        "/api/collect", json={"source": "GitHub repositories", "count": 3, "ai": {"provider": "OpenAI", "api_key": "typed"}}
    ).json()
    assert len(body["rows"]) == 3
    assert body["ai_errors"] == ["openai package missing"]


def test_trends_compares_with_earlier_snapshot(client):
    payload = {"source": "GitHub repositories", "count": 3, "query": "python"}
    first = client.post("/api/collect", json=payload).json()
    single = client.get("/api/trends", params={"snapshot_id": first["snapshot_id"]}).json()
    assert single["earlier"] == [] and single["diff"] is None

    client.state.update(stars=[15, 20, 25, 40], at="2026-01-02T00:00:00+00:00")
    second = client.post("/api/collect", json={**payload, "fresh": True}).json()
    body = client.get("/api/trends", params={"snapshot_id": second["snapshot_id"]}).json()
    assert body["older_id"] == first["snapshot_id"]
    diff = body["diff"]
    assert diff["metric"] == "stars" and diff["metric_name"] == "Stars"
    assert [r["id"] for r in diff["new"]] == ["r3"]
    assert diff["up"] == 1 and diff["down"] == 1
    assert abs(diff["changes"][0]["change"]) == 5.0
    assert body["series"]["records"][0]["id"] == "r3"
    assert {p["collected_at"] for p in body["series"]["points"]} == {"2026-01-01T00:00:00+00:00", "2026-01-02T00:00:00+00:00"}


def test_trends_errors(client):
    assert client.get("/api/trends", params={"snapshot_id": 999}).status_code == 404
    payload = {"source": "GitHub repositories", "count": 3}
    client.post("/api/collect", json=payload)
    client.state["at"] = "2026-01-02T00:00:00+00:00"
    second = client.post("/api/collect", json={**payload, "fresh": True}).json()
    for wrong in (second["snapshot_id"], 999):
        response = client.get("/api/trends", params={"snapshot_id": second["snapshot_id"], "older_id": wrong})
        assert response.status_code == 400


def test_kaggle_package_and_overwrite(client, tmp_path):
    first = client.post("/api/collect", json={"source": "GitHub repositories", "count": 3, "query": "python"}).json()
    payload = {"snapshot_id": first["snapshot_id"], "username": "someone", "slug": "My Data", "source_label": first["label"]}
    created = client.post("/api/kaggle", json=payload)
    assert created.status_code == 200
    folder = tmp_path / "output" / "my-data"
    assert (folder / "dataset.csv").exists()
    assert created.json()["records"] == 3
    assert client.get("/api/kaggle/exists", params={"slug": "my data"}).json()["exists"] is True
    assert client.post("/api/kaggle", json=payload).status_code == 409
    assert client.post("/api/kaggle", json={**payload, "overwrite": True}).status_code == 200


def test_hosted_demo_disables_kaggle(client, monkeypatch):
    assert client.get("/api/config").json()["hosted"] is False
    monkeypatch.setattr(server, "HOSTED", True)
    assert client.get("/api/config").json()["hosted"] is True
    response = client.post("/api/kaggle", json={"rows": [{"id": 1}], "username": "a", "slug": "b", "source_label": "x"})
    assert response.status_code == 403


def test_cache_headers(client):
    assert client.get("/api/config").headers["cache-control"] == "no-store"
    assert client.get("/").headers["cache-control"] == "no-cache"


def test_kaggle_validation(client):
    assert client.post("/api/kaggle", json={"rows": [], "username": "a", "slug": "b", "source_label": "x"}).status_code == 400
    assert client.post("/api/kaggle", json={"rows": [{"id": 1}], "username": " ", "slug": "b", "source_label": "x"}).status_code == 400
    assert client.post("/api/kaggle", json={"rows": [{"id": 1}], "username": "a", "slug": "!!!", "source_label": "x"}).status_code == 400
