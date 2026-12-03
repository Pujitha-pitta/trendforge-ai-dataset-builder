"""Offline tests for snapshot history and comparison."""

from __future__ import annotations

import history
import track
import trendforge as tf


def _repo(name: str, stars, **extra):
    row = {"id": f"github:{name}", "title": name, "url": f"https://github.com/{name}", "score": stars, "stars": stars}
    row.update(extra)
    return row


def test_save_list_and_load_round_trip(tmp_path):
    db = tmp_path / "h.db"
    rows = [_repo("a/one", 10), _repo("b/two", 5)]
    snapshot_id = history.save_snapshot(rows, "GitHub repositories", "GitHub repositories · x", "2026-12-01T10:00:00+00:00", db)

    listed = history.list_snapshots("GitHub repositories · x", db)
    assert listed["id"].tolist() == [snapshot_id]
    assert listed["record_count"].tolist() == [2]
    assert history.load_snapshot(snapshot_id, db) == rows


def test_same_fetch_is_not_saved_twice(tmp_path):
    db = tmp_path / "h.db"
    args = ([_repo("a/one", 1)], "GitHub repositories", "label", "2026-12-01T10:00:00+00:00", db)
    assert history.save_snapshot(*args) == history.save_snapshot(*args)
    assert len(history.list_snapshots("label", db)) == 1


def test_list_is_newest_first_and_filtered_by_label(tmp_path):
    db = tmp_path / "h.db"
    history.save_snapshot([_repo("a/one", 1)], "s", "label", "2026-12-01T10:00:00+00:00", db)
    history.save_snapshot([_repo("a/one", 2)], "s", "label", "2026-12-02T10:00:00+00:00", db)
    history.save_snapshot([_repo("a/one", 3)], "s", "other", "2026-12-03T10:00:00+00:00", db)
    assert history.list_snapshots("label", db)["collected_at"].tolist() == ["2026-12-02T10:00:00+00:00", "2026-12-01T10:00:00+00:00"]
    assert len(history.list_snapshots(db_path=db)) == 3


def test_missing_database_lists_nothing(tmp_path):
    assert history.list_snapshots("x", tmp_path / "none.db").empty
    assert not (tmp_path / "none.db").exists()


def test_compare_finds_new_dropped_and_changes():
    older = [_repo("a/one", 100), _repo("b/two", 50), _repo("c/gone", 10)]
    newer = [_repo("a/one", 130), _repo("b/two", 45), _repo("d/new", 7)]
    diff = history.compare_snapshots(older, newer)

    assert diff["metric"] == "score"
    assert [row["id"] for row in diff["new"]] == ["github:d/new"]
    assert [row["id"] for row in diff["dropped"]] == ["github:c/gone"]
    changes = diff["changes"]
    assert changes["id"].tolist() == ["github:a/one", "github:b/two"]  # biggest absolute change first
    assert changes["change"].tolist() == [30, -5]
    assert changes["change_pct"].round(1).tolist() == [30.0, -10.0]


def test_compare_ignores_blank_metrics():
    older = [{"id": "x", "title": "x", "score": ""}]
    newer = [{"id": "x", "title": "x", "score": ""}]
    diff = history.compare_snapshots(older, newer)
    assert diff["metric"] is None and diff["changes"].empty


def test_metric_history_over_snapshots(tmp_path):
    db = tmp_path / "h.db"
    for day, stars in [(1, 10), (2, 12), (3, 15)]:
        history.save_snapshot([_repo("a/one", stars), _repo("b/two", 1)], "s", "label", f"2026-12-0{day}T10:00:00+00:00", db)
    points = history.metric_history("label", "stars", ["github:a/one"], db)
    assert points["value"].tolist() == [10, 12, 15]
    assert set(points["id"]) == {"github:a/one"}


def test_delete_snapshot_removes_its_records(tmp_path):
    db = tmp_path / "h.db"
    snapshot_id = history.save_snapshot([_repo("a/one", 1)], "s", "label", "2026-12-01T10:00:00+00:00", db)
    history.delete_snapshot(snapshot_id, db)
    assert history.list_snapshots("label", db).empty
    assert history.load_snapshot(snapshot_id, db) == []


def test_track_script_saves_a_snapshot(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(history, "HISTORY_DB", tmp_path / "h.db")
    monkeypatch.setattr(track, "HISTORY_DB", tmp_path / "h.db")
    monkeypatch.setattr(tf, "collect_github_repositories", lambda count, query: [_repo("a/one", 5)])

    assert track.main(["GitHub repositories", "--query", "stars:>1", "--count", "10"]) == 0
    assert "Saved snapshot" in capsys.readouterr().out
    assert len(history.list_snapshots("GitHub repositories · stars:>1")) == 1


def test_track_script_reports_failures(monkeypatch, capsys):
    def boom(count, query):
        raise ValueError("No location matched")

    monkeypatch.setattr(tf, "collect_open_meteo_forecast", boom)
    assert track.main(["Open-Meteo weather", "--query", "Nowhere"]) == 1
    assert "No location matched" in capsys.readouterr().err
