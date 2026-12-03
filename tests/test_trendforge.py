"""Offline tests for TrendForge. No real API is called; network functions are replaced with fakes."""

from __future__ import annotations

import json
import sys
import types

import pytest
import requests

import trendforge as tf


def _row(record_id: str, **extra):
    row = {"id": record_id, "type": "paper", "title": f"Title {record_id}", "url": f"https://example.org/{record_id}",
           "domain": "example.org", "created_at": "", "text": "", "source": "Fake API", "ai_topic": "", "ai_summary": ""}
    row.update(extra)
    return row


def _http_error(status: int) -> requests.HTTPError:
    response = requests.Response()
    response.status_code = status
    return requests.HTTPError(f"{status} error", response=response)


def _raises(exc: Exception):
    def collector(*args, **kwargs):
        raise exc
    return collector


@pytest.mark.parametrize("raw, expected", [
    ("2024-01-05T12:30:00Z", "2024-01-05T12:30:00+00:00"),            # arXiv / Wikipedia
    ("2024-01-05T12:30:00.000Z", "2024-01-05T12:30:00+00:00"),        # HN Algolia
    ("2024-01-05T14:30:00+02:00", "2024-01-05T12:30:00+00:00"),       # converted to UTC
    ("2024-01-05", "2024-01-05"),                                     # Crossref full date
    ("2024-01", "2024-01"),                                           # Crossref month only
    ("2024", "2024"),
    ("2024 Jan 5", "2024-01-05"),                                     # PubMed
    ("2024 Sep", "2024-09"),
    ("2024 Jan-Feb", "2024-01"),
    ("2023 Winter", "2023"),                                          # season: keep only the year
    ("", ""),
    (None, ""),
    ("not a date", "not a date"),                                     # unknown values pass through
])
def test_normalize_date(raw, expected):
    assert tf.normalize_date(raw) == expected


def test_dedupe_matches_doi_url_and_id():
    rows = [
        _row("crossref:10.1/abc", doi="10.1/ABC", url="https://doi.org/10.1/abc"),
        _row("pubmed:1", doi="10.1/abc", url="https://pubmed.ncbi.nlm.nih.gov/1/"),   # same DOI, different case
        _row("hn:1", url="https://example.org/post/"),
        _row("hn:2", url="https://example.org/post"),                               # same URL, trailing slash
        _row("hn:1", url="https://example.org/other"),                              # same ID
        _row("unique"),
    ]
    kept = [row["id"] for row in tf.dedupe_records(rows)]
    assert kept == ["crossref:10.1/abc", "hn:1", "unique"]


def test_dedupe_keeps_weather_days_that_share_a_url():
    days = [_row(f"open-meteo:1,2:2024-01-0{i}", type="weather_forecast", url="https://open-meteo.com/") for i in range(1, 4)]
    assert len(tf.dedupe_records(days)) == 3


def test_friendly_error_messages():
    assert "rate limit" in tf.friendly_error(_http_error(429))
    assert "rate limit" in tf.friendly_error(_http_error(403))
    assert "HTTP 500" in tf.friendly_error(_http_error(500))
    assert "timed out" in tf.friendly_error(requests.Timeout())


def test_project_topic_reports_failed_providers_and_keeps_others(monkeypatch):
    def fake(prefix):
        return lambda *args, **kwargs: [_row(f"{prefix}:1", created_at="2024 Mar 7")]

    monkeypatch.setattr(tf, "collect_hacker_news_topic", _raises(_http_error(429)))
    monkeypatch.setattr(tf, "collect_github_repositories", fake("github"))
    monkeypatch.setattr(tf, "collect_stackoverflow_questions", fake("so"))
    monkeypatch.setattr(tf, "collect_arxiv_papers", _raises(ValueError("bad feed")))
    monkeypatch.setattr(tf, "collect_open_library_books", fake("ol"))
    monkeypatch.setattr(tf, "collect_wikipedia_articles", fake("wiki"))
    monkeypatch.setattr(tf, "collect_crossref_works", fake("cr"))
    monkeypatch.setattr(tf, "collect_pubmed_articles", fake("pm"))

    rows, label, info = tf.collect_dataset("Project topic search", 16, query="food waste")

    assert label == "Project topic search · food waste"
    assert len(rows) == 6
    assert all(row["project_topic"] == "food waste" for row in rows)
    assert all(row["created_at"] == "2024-03-07" for row in rows)
    report = {p["provider"]: p for p in info["providers"]}
    assert list(report) == tf.TOPIC_PROVIDERS  # stable order
    assert "rate limit" in report["Hacker News"]["error"]
    assert report["arXiv"]["error"] == "bad feed"
    assert report["GitHub"] == {"provider": "GitHub", "records": 1, "error": ""}


def test_project_topic_with_no_results_explains_why(monkeypatch):
    for name in ("collect_hacker_news_topic", "collect_github_repositories", "collect_stackoverflow_questions",
                 "collect_arxiv_papers", "collect_open_library_books", "collect_wikipedia_articles",
                 "collect_crossref_works", "collect_pubmed_articles"):
        monkeypatch.setattr(tf, name, _raises(requests.ConnectionError()))
    with pytest.raises(ValueError, match="could not connect"):
        tf.collect_dataset("Project topic search", 10, query="anything")


def test_single_source_reports_duplicates(monkeypatch):
    monkeypatch.setattr(tf, "collect_crossref_works", lambda count, query: [_row("a", doi="10.1/x"), _row("b", doi="10.1/x")])
    rows, _, info = tf.collect_dataset("Crossref works", 10, query="x")
    assert [row["id"] for row in rows] == ["a"]
    assert info["providers"] == [] and info["duplicates_removed"] == 1
    assert info["fetched_at"].endswith("+00:00")


class _FakeCompletions:
    """Fake OpenAI chat completions: the second call fails, others label every record."""

    def __init__(self):
        self.calls = 0

    def create(self, *, messages, **kwargs):
        self.calls += 1
        if self.calls == 2:
            raise RuntimeError("rate limited")
        items = [{"id": item["id"], "topic": "Food", "summary": "A record."} for item in json.loads(messages[1]["content"])]
        message = types.SimpleNamespace(content=json.dumps({"items": items}))
        return types.SimpleNamespace(choices=[types.SimpleNamespace(message=message)])


def _install_fake_openai(monkeypatch, completions):
    client = types.SimpleNamespace(chat=types.SimpleNamespace(completions=completions))
    monkeypatch.setitem(sys.modules, "openai", types.SimpleNamespace(OpenAI=lambda api_key: client))


def test_enrich_keeps_labels_from_batches_before_a_failure(monkeypatch):
    completions = _FakeCompletions()
    _install_fake_openai(monkeypatch, completions)
    rows = [_row(str(i)) for i in range(45)]  # three batches of up to 20

    result, errors = tf.enrich_with_ai(rows, api_key="test", model="test-model")

    assert completions.calls == 3                  # carried on after the middle batch failed
    assert len(errors) == 1 and "records 21–40" in errors[0]
    assert all(row["ai_topic"] == "Food" for row in result[:20])
    assert all(row["ai_topic"] == "" for row in result[20:40])
    assert all(row["ai_topic"] == "Food" for row in result[40:])


def test_enrich_stops_when_the_first_batch_fails(monkeypatch):
    class AlwaysFails:
        calls = 0

        def create(self, **kwargs):
            AlwaysFails.calls += 1
            raise RuntimeError("invalid api key")

    _install_fake_openai(monkeypatch, AlwaysFails())
    rows = [_row(str(i)) for i in range(45)]
    _, errors = tf.enrich_with_ai(rows, api_key="bad", model="m")
    assert AlwaysFails.calls == 1
    assert "invalid api key" in errors[0]


def test_kaggle_package_metadata_and_overwrite_guard(tmp_path, monkeypatch):
    monkeypatch.setattr(tf, "OUTPUT", tmp_path)
    rows = [_row("a", score=10, project_topic="food waste"), _row("b", score=3, project_topic="food waste")]

    folder = tf.prepare_kaggle_package(rows, "someone", "Food Waste Snapshot!", "Project topic search · food waste")

    assert folder == tmp_path / "food-waste-snapshot"
    metadata = json.loads((folder / "dataset-metadata.json").read_text(encoding="utf-8"))
    assert metadata["id"] == "someone/food-waste-snapshot"
    assert metadata["title"] == "Project topic search: food waste"
    fields = {f["name"]: f for f in metadata["resources"][0]["schema"]["fields"]}
    assert fields["score"]["type"] == "integer"
    assert fields["title"]["type"] == "string"
    assert fields["created_at"]["description"]
    assert (folder / "dataset.csv").exists()

    with pytest.raises(FileExistsError):
        tf.prepare_kaggle_package(rows, "someone", "food-waste-snapshot", "Project topic search · food waste")
    tf.prepare_kaggle_package(rows[:1], "someone", "food-waste-snapshot", "Project topic search · food waste", overwrite=True)
    assert (folder / "dataset.csv").read_text(encoding="utf-8").count("\n") == 2  # header + 1 row


def test_kaggle_title_is_trimmed_to_fifty_characters(tmp_path, monkeypatch):
    monkeypatch.setattr(tf, "OUTPUT", tmp_path)
    folder = tf.prepare_kaggle_package([_row("a")], "u", "long", "Project topic search · " + "very long topic " * 6)
    title = json.loads((folder / "dataset-metadata.json").read_text(encoding="utf-8"))["title"]
    assert 6 <= len(title) <= 50


def test_github_pages_past_100_results(monkeypatch):
    pages = []

    def fake_get_json(url, *, params=None, headers=None, timeout=20):
        pages.append(params["page"])
        start = (params["page"] - 1) * 100
        size = min(params["per_page"], 250 - start)  # pretend 250 repos match
        return {"items": [{"full_name": f"o/r{start + i}", "stargazers_count": 1} for i in range(max(size, 0))]}

    monkeypatch.setattr(tf, "_get_json", fake_get_json)
    rows = tf.collect_github_repositories(240, "x")
    assert len(rows) == 240 and pages == [1, 2, 3]
    assert len(tf.collect_github_repositories(500, "x")) == 250  # stops when results run out


def test_stackoverflow_pages_until_has_more_is_false(monkeypatch):
    def fake_get_json(url, *, params=None, headers=None, timeout=20):
        page = params["page"]
        items = [{"question_id": page * 1000 + i, "title": "q", "tags": []} for i in range(params["pagesize"])]
        return {"items": items, "has_more": page < 2}

    monkeypatch.setattr(tf, "_get_json", fake_get_json)
    assert len(tf.collect_stackoverflow_questions(150)) == 150
    assert len(tf.collect_stackoverflow_questions(500)) == 200  # only two pages exist


def test_counts_above_the_limit_are_rejected_and_weather_is_capped(monkeypatch):
    with pytest.raises(ValueError, match="between 1 and 500"):
        tf.collect_dataset("Hacker News", tf.MAX_RECORDS + 1)
    seen = {}

    def fake_weather(count, location):
        seen["count"] = count
        return []

    monkeypatch.setattr(tf, "collect_open_meteo_forecast", fake_weather)
    _, label, _ = tf.collect_dataset("Open-Meteo weather", 200, query="Oslo")
    assert seen["count"] == 16 and label == "Open-Meteo weather · Oslo · 16 days"


def test_registry_keeps_app_source_order():
    assert list(tf.SOURCES) == [
        "Hacker News", "GitHub repositories", "Stack Overflow questions", "arXiv papers", "Open Library books",
        "Project topic search", "Wikipedia articles", "Crossref works", "PubMed articles", "Open-Meteo weather",
    ]
    with pytest.raises(ValueError, match="Unsupported source"):
        tf.collect_dataset("Nope", 10)


@pytest.mark.parametrize("model, sends_temperature", [("gpt-5-mini", False), ("o4-mini", False), ("gpt-4.1-mini", True), ("gpt-4o-mini", True)])
def test_temperature_only_sent_to_models_that_accept_it(monkeypatch, model, sends_temperature):
    seen = {}

    class Recorder:
        def create(self, **kwargs):
            seen.update(kwargs)
            message = types.SimpleNamespace(content='{"items": []}')
            return types.SimpleNamespace(choices=[types.SimpleNamespace(message=message)])

    _install_fake_openai(monkeypatch, Recorder())
    tf.enrich_with_ai([_row("a")], api_key="k", model=model)
    assert ("temperature" in seen) is sends_temperature
    assert seen["model"] == model


def test_gemini_uses_its_endpoint_and_skips_openai_only_options(monkeypatch):
    created = {}
    seen = {}

    class Recorder:
        def create(self, **kwargs):
            seen.update(kwargs)
            # Gemini may wrap JSON in a code fence; it must still be read.
            content = '```json\n{"items": [{"id": "a", "topic": "Food", "summary": "A record."}]}\n```'
            return types.SimpleNamespace(choices=[types.SimpleNamespace(message=types.SimpleNamespace(content=content))])

    def fake_openai(**kwargs):
        created.update(kwargs)
        return types.SimpleNamespace(chat=types.SimpleNamespace(completions=Recorder()))

    monkeypatch.setitem(sys.modules, "openai", types.SimpleNamespace(OpenAI=fake_openai))
    rows, errors = tf.enrich_with_ai([_row("a")], api_key="g-key", model="", provider="Gemini")

    assert errors == []
    assert created == {"api_key": "g-key", "base_url": tf.AI_PROVIDERS["Gemini"]["base_url"]}
    assert seen["model"] == tf.AI_PROVIDERS["Gemini"]["default_model"]
    assert "response_format" not in seen and "temperature" not in seen
    assert rows[0]["ai_topic"] == "Food"


@pytest.mark.parametrize("reply, topic", [
    ('{"items": [{"id": "a", "topic": "T"}]}', "T"),
    ('Here you go:\n{"items": [{"id": "a", "topic": "T"}]}\nThanks', "T"),
])
def test_ai_reply_parsing_tolerates_extra_text(reply, topic):
    assert tf._parse_ai_items(reply)[0]["topic"] == topic


def test_ai_reply_without_json_is_reported(monkeypatch):
    class NoJson:
        def create(self, **kwargs):
            return types.SimpleNamespace(choices=[types.SimpleNamespace(message=types.SimpleNamespace(content="Sorry, I can't."))])

    _install_fake_openai(monkeypatch, NoJson())
    rows, errors = tf.enrich_with_ai([_row("a")], api_key="k", model="m")
    assert rows[0]["ai_topic"] == "" and "did not contain JSON" in errors[0]


def test_unknown_ai_provider_is_rejected(monkeypatch):
    _install_fake_openai(monkeypatch, None)
    with pytest.raises(ValueError, match="Unsupported AI provider"):
        tf.enrich_with_ai([_row("a")], api_key="k", model="m", provider="Nope")


def test_invalid_slug_is_rejected():
    with pytest.raises(ValueError):
        tf.package_folder("!!!")
