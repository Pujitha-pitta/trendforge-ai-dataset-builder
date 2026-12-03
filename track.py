"""Collect one snapshot and save it to history, for running on a schedule.

Examples:
    python track.py "GitHub repositories" --query "language:python stars:>5000" --count 100
    python track.py "Hacker News" --feed top --count 60
    python track.py "Project topic search" --query "food waste" --count 80

Each run adds a snapshot that the app's Trends tab can compare with earlier ones,
as long as the source and filters match the search you open in the app.
"""

from __future__ import annotations

import argparse
import sys

from dotenv import load_dotenv

from history import HISTORY_DB, list_snapshots, save_snapshot
from trendforge import MAX_RECORDS, SOURCES, collect_dataset, friendly_error


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Save a TrendForge snapshot to local history.")
    parser.add_argument("source", choices=list(SOURCES), help="Data source, exactly as named in the app.")
    parser.add_argument("--count", type=int, default=30, help=f"Number of records (1-{MAX_RECORDS}; forecast days for weather).")
    parser.add_argument("--query", default="", help="Search text, GitHub qualifiers, topic, or location.")
    parser.add_argument("--feed", default="top", help="Hacker News feed: top, new, best, ask, show, or jobs.")
    parser.add_argument("--tag", default="", help="Stack Overflow tags, separated by semicolons.")
    parser.add_argument("--sort", default="votes", help="Stack Overflow ranking.")
    args = parser.parse_args(argv)

    load_dotenv()  # Picks up GITHUB_TOKEN if set.
    query = args.query or ("stars:>100" if args.source == "GitHub repositories" else "")
    try:
        rows, label, info = collect_dataset(args.source, args.count, feed=args.feed, query=query, tag=args.tag, sort=args.sort)
    except Exception as exc:
        print(f"Collection failed: {friendly_error(exc)}", file=sys.stderr)
        return 1
    for provider in info["providers"]:
        if provider["error"]:
            print(f"Skipped {provider['provider']}: {provider['error']}", file=sys.stderr)
    snapshot_id = save_snapshot(rows, args.source, label, info["fetched_at"])
    total = len(list_snapshots(label))
    print(f"Saved snapshot {snapshot_id}: {len(rows)} records for '{label}' ({total} snapshot(s) of this search in {HISTORY_DB}).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
