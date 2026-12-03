"""Local snapshot history: save each collection and see how records change over time.

Snapshots live in a SQLite file (``history/trendforge.db`` by default, git-ignored).
A snapshot's ``label`` (for example "GitHub repositories · stars:>1000") groups runs of
the same search, so later runs can be compared with earlier ones.
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

import pandas as pd

HISTORY_DB = Path(__file__).parent / "history" / "trendforge.db"

# Numeric fields worth tracking, in order of preference for each source.
TRACKED_METRICS = ["score", "stars", "forks", "comments", "answers", "views", "citations", "open_issues", "edition_count", "word_count"]
METRIC_NAMES = {
    "score": "Score", "stars": "Stars", "forks": "Forks", "comments": "Comments", "answers": "Answers",
    "views": "Views", "citations": "Citations", "open_issues": "Open issues", "edition_count": "Editions", "word_count": "Words",
}


def _connect(db_path: Path | str | None = None) -> sqlite3.Connection:
    path = Path(db_path or HISTORY_DB)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS snapshots (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            source TEXT NOT NULL,
            label TEXT NOT NULL,
            collected_at TEXT NOT NULL,
            record_count INTEGER NOT NULL,
            UNIQUE (label, collected_at)
        );
        CREATE TABLE IF NOT EXISTS records (
            snapshot_id INTEGER NOT NULL REFERENCES snapshots(id) ON DELETE CASCADE,
            record_id TEXT NOT NULL,
            data TEXT NOT NULL,
            PRIMARY KEY (snapshot_id, record_id)
        );
        CREATE INDEX IF NOT EXISTS snapshots_by_label ON snapshots (label, collected_at);
        """
    )
    return conn


def save_snapshot(rows: list[dict[str, Any]], source: str, label: str, collected_at: str, db_path: Path | str | None = None) -> int:
    """Store a snapshot and return its ID.

    Saving the same label and ``collected_at`` twice (for example, a cached result shown
    again) returns the existing snapshot instead of storing a duplicate.
    """
    conn = _connect(db_path)
    try:
        with conn:
            existing = conn.execute("SELECT id FROM snapshots WHERE label = ? AND collected_at = ?", (label, collected_at)).fetchone()
            if existing:
                return int(existing[0])
            cursor = conn.execute(
                "INSERT INTO snapshots (source, label, collected_at, record_count) VALUES (?, ?, ?, ?)",
                (source, label, collected_at, len(rows)),
            )
            snapshot_id = int(cursor.lastrowid)
            conn.executemany(
                "INSERT OR IGNORE INTO records (snapshot_id, record_id, data) VALUES (?, ?, ?)",
                [(snapshot_id, str(row.get("id", "")), json.dumps(row, ensure_ascii=False, default=str)) for row in rows],
            )
        return snapshot_id
    finally:
        conn.close()


def list_snapshots(label: str | None = None, db_path: Path | str | None = None) -> pd.DataFrame:
    """Snapshots newest first, optionally only those of one search label."""
    columns = ["id", "source", "label", "collected_at", "record_count"]
    if not Path(db_path or HISTORY_DB).exists():
        return pd.DataFrame(columns=columns)
    query = f"SELECT {', '.join(columns)} FROM snapshots"
    params: tuple[Any, ...] = ()
    if label is not None:
        query += " WHERE label = ?"
        params = (label,)
    conn = _connect(db_path)
    try:
        rows = conn.execute(query + " ORDER BY collected_at DESC, id DESC", params).fetchall()
    finally:
        conn.close()
    return pd.DataFrame(rows, columns=columns)


def load_snapshot(snapshot_id: int, db_path: Path | str | None = None) -> list[dict[str, Any]]:
    conn = _connect(db_path)
    try:
        rows = conn.execute("SELECT data FROM records WHERE snapshot_id = ? ORDER BY rowid", (snapshot_id,)).fetchall()
    finally:
        conn.close()
    return [json.loads(data) for (data,) in rows]


def delete_snapshot(snapshot_id: int, db_path: Path | str | None = None) -> None:
    conn = _connect(db_path)
    try:
        with conn:
            conn.execute("DELETE FROM snapshots WHERE id = ?", (snapshot_id,))
    finally:
        conn.close()


def _number(value: Any) -> float | None:
    number = pd.to_numeric(value, errors="coerce")
    return None if pd.isna(number) else float(number)


def tracked_metric(rows: list[dict[str, Any]]) -> str | None:
    """The first tracked numeric field that has values in these rows."""
    for metric in TRACKED_METRICS:
        if any(_number(row.get(metric)) is not None for row in rows):
            return metric
    return None


def compare_snapshots(older: list[dict[str, Any]], newer: list[dict[str, Any]], metric: str | None = None) -> dict[str, Any]:
    """What changed between two snapshots of the same search.

    Returns ``new`` and ``dropped`` records, the ``metric`` compared, and ``changes``:
    a DataFrame of records in both snapshots whose metric moved, biggest change first.
    """
    old_by_id = {str(row.get("id")): row for row in older}
    new_by_id = {str(row.get("id")): row for row in newer}
    metric = metric or tracked_metric(newer) or tracked_metric(older)
    changes = []
    if metric:
        for record_id in new_by_id.keys() & old_by_id.keys():
            before = _number(old_by_id[record_id].get(metric))
            after = _number(new_by_id[record_id].get(metric))
            if before is None or after is None or before == after:
                continue
            changes.append({
                "id": record_id,
                "title": new_by_id[record_id].get("title", ""),
                "before": before,
                "after": after,
                "change": after - before,
                "change_pct": (after - before) / before * 100 if before else None,
            })
    frame = pd.DataFrame(changes, columns=["id", "title", "before", "after", "change", "change_pct"])
    if not frame.empty:
        frame = frame.reindex(frame["change"].abs().sort_values(ascending=False).index).reset_index(drop=True)
    return {
        "metric": metric,
        "new": [new_by_id[i] for i in new_by_id if i not in old_by_id],
        "dropped": [old_by_id[i] for i in old_by_id if i not in new_by_id],
        "changes": frame,
    }


def metric_history(label: str, metric: str, record_ids: list[str], db_path: Path | str | None = None) -> pd.DataFrame:
    """One row per (snapshot, record) with the metric's value, for charting over time."""
    columns = ["collected_at", "id", "title", "value"]
    if not record_ids or not Path(db_path or HISTORY_DB).exists():
        return pd.DataFrame(columns=columns)
    placeholders = ",".join("?" for _ in record_ids)
    conn = _connect(db_path)
    try:
        found = conn.execute(
            f"""SELECT s.collected_at, r.data FROM records r JOIN snapshots s ON s.id = r.snapshot_id
                WHERE s.label = ? AND r.record_id IN ({placeholders}) ORDER BY s.collected_at""",
            (label, *record_ids),
        ).fetchall()
    finally:
        conn.close()
    points = []
    for collected_at, data in found:
        row = json.loads(data)
        value = _number(row.get(metric))
        if value is not None:
            points.append({"collected_at": collected_at, "id": str(row.get("id")), "title": row.get("title", ""), "value": value})
    return pd.DataFrame(points, columns=columns)
