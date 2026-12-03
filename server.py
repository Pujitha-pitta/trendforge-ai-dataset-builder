"""TrendForge web server: a JSON API over trendforge.py and history.py, plus the React UI.

Run ``python server.py`` and open http://127.0.0.1:8000. The UI is served from
``web/dist`` (build it once with ``npm run build`` inside ``web/``).

API keys sent by the browser are used for one request and never stored, logged,
or returned. Keys in ``.env`` stay on the server: the UI only learns that one exists.
"""

from __future__ import annotations

import copy
import math
import os
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from history import METRIC_NAMES, compare_snapshots, list_snapshots, load_snapshot, metric_history, save_snapshot
from trendforge import (
    AI_PROVIDERS,
    DEFAULT_AI_PROVIDER,
    MAX_RECORDS,
    SOURCE_REGISTRY,
    collect_dataset,
    enrich_with_ai,
    friendly_error,
    package_folder,
    prepare_kaggle_package,
)

import history
import trendforge

load_dotenv()

# Hosted demos (Vercel sets VERCEL=1) can only write under /tmp, and that disk is temporary.
HOSTED = bool(os.getenv("VERCEL") or os.getenv("TRENDFORGE_HOSTED"))
DATA_DIR = os.getenv("TRENDFORGE_DATA_DIR", "/tmp/trendforge" if os.getenv("VERCEL") else "")
if DATA_DIR:
    history.HISTORY_DB = Path(DATA_DIR) / "history" / "trendforge.db"
    trendforge.OUTPUT = Path(DATA_DIR) / "output"

WEB_DIST = Path(__file__).parent / "web" / "dist"
CACHE_TTL_SECONDS = 900
TREND_SERIES = 5  # Records drawn on the trend chart; matches the UI's five chart colors.

app = FastAPI(title="TrendForge", version="3.0")

_cache: dict[tuple[Any, ...], tuple[float, Any]] = {}
_cache_lock = threading.Lock()


@app.middleware("http")
async def cache_headers(request: Request, call_next):
    """Built asset names change with every build, so they can be cached forever; index.html must
    always be revalidated, or browsers keep loading the previous build after an update."""
    response = await call_next(request)
    path = request.url.path
    if path.startswith("/assets/"):
        response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
    elif path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    else:
        response.headers["Cache-Control"] = "no-cache"
    return response


def _clean(value: Any) -> Any:
    """Make values JSON-safe: NaN and infinity become null."""
    if isinstance(value, float) and (math.isnan(value) or math.isinf(value)):
        return None
    if isinstance(value, dict):
        return {key: _clean(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_clean(item) for item in value]
    return value


def _cached_collect(source: str, count: int, feed: str, query: str, tag: str, sort: str, fresh: bool):
    """The same search within 15 minutes reuses results instead of calling the APIs again."""
    key = (source, count, feed, query, tag, sort)
    now = time.monotonic()
    with _cache_lock:
        for stale in [k for k, (at, _) in _cache.items() if now - at > CACHE_TTL_SECONDS]:
            del _cache[stale]
        if not fresh and key in _cache:
            return copy.deepcopy(_cache[key][1])
    result = collect_dataset(source, count, feed=feed, query=query, tag=tag, sort=sort)
    with _cache_lock:
        _cache[key] = (time.monotonic(), result)
    return copy.deepcopy(result)


class AISettings(BaseModel):
    provider: str = DEFAULT_AI_PROVIDER
    api_key: str = Field(default="", repr=False)
    use_env_key: bool = False
    model: str = ""


class CollectRequest(BaseModel):
    source: str
    count: int = Field(ge=1, le=MAX_RECORDS)
    feed: str = "top"
    query: str = ""
    tag: str = ""
    sort: str = "votes"
    fresh: bool = False
    save_history: bool = True
    ai: AISettings | None = None


class KaggleRequest(BaseModel):
    snapshot_id: int | None = None
    rows: list[dict[str, Any]] | None = Field(default=None, max_length=MAX_RECORDS)
    username: str
    slug: str
    source_label: str
    overwrite: bool = False


@app.get("/api/config")
def config() -> dict[str, Any]:
    """Sources, AI providers, and limits the UI needs. Never includes key values."""
    return {
        "max_records": MAX_RECORDS,
        "hosted": HOSTED,
        "sources": [{"name": name, "slug": spec.slug, "max_count": spec.max_count} for name, spec in SOURCE_REGISTRY.items()],
        "github_token": bool(os.getenv("GITHUB_TOKEN", "").strip()),
        "default_provider": DEFAULT_AI_PROVIDER,
        "providers": [
            {
                "name": name,
                "default_model": os.getenv(settings["model_env"], "").strip() or settings["default_model"],
                "key_url": settings["key_url"],
                "has_env_key": bool(os.getenv(settings["key_env"], "").strip()),
                "paid": name != "Gemini",
            }
            for name, settings in AI_PROVIDERS.items()
        ],
    }


@app.post("/api/collect")
def collect(request: CollectRequest) -> dict[str, Any]:
    if request.source not in SOURCE_REGISTRY:
        raise HTTPException(400, f"Unsupported source: {request.source}")
    query = request.query.strip()
    if request.source == "GitHub repositories" and not query:
        query = "stars:>100"
    try:
        rows, label, info = _cached_collect(
            request.source, request.count, request.feed, query, request.tag.strip(), request.sort, request.fresh
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    except Exception as exc:
        raise HTTPException(502, f"Could not build the dataset: {friendly_error(exc)}") from exc

    ai_errors: list[str] = []
    ai = request.ai
    if ai and rows:
        settings = AI_PROVIDERS.get(ai.provider)
        if settings is None:
            raise HTTPException(400, f"Unknown AI provider: {ai.provider}")
        api_key = ai.api_key.strip() or (os.getenv(settings["key_env"], "").strip() if ai.use_env_key else "")
        if api_key:
            model = ai.model.strip() or os.getenv(settings["model_env"], "").strip() or settings["default_model"]
            try:
                rows, ai_errors = enrich_with_ai(rows, api_key=api_key, model=model, provider=ai.provider)
            except Exception as exc:  # e.g. the openai package is missing; keep the collected data.
                ai_errors = [str(exc)]

    snapshot_id = None
    history_error = None
    if request.save_history and rows:
        try:
            snapshot_id = save_snapshot(rows, request.source, label, info["fetched_at"])
        except Exception as exc:  # A full disk or read-only folder must not lose the dataset.
            history_error = f"Could not save this snapshot to history: {exc}"

    return _clean({
        "rows": rows,
        "label": label,
        "source": request.source,
        "slug": SOURCE_REGISTRY[request.source].slug,
        "info": info,
        "ai_errors": ai_errors,
        "snapshot_id": snapshot_id,
        "history_error": history_error,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    })


def _records(frame: pd.DataFrame) -> list[dict[str, Any]]:
    return _clean(frame.astype(object).where(frame.notna(), None).to_dict(orient="records"))


def _brief(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [{"id": str(row.get("id", "")), "title": row.get("title", ""), "url": row.get("url", "")} for row in rows]


@app.get("/api/trends")
def trends(snapshot_id: int, older_id: int | None = None) -> dict[str, Any]:
    """Compare a snapshot with an earlier one of the same search, and the tracked metric over time."""
    every = list_snapshots()
    match = every[every["id"] == snapshot_id]
    if match.empty:
        raise HTTPException(404, "Snapshot not found.")
    label = str(match.iloc[0]["label"])
    snapshots = list_snapshots(label)
    listing = [
        {"id": int(row.id), "collected_at": row.collected_at, "record_count": int(row.record_count)}
        for row in snapshots.itertuples()
    ]
    earlier = [item for item in listing if item["id"] != snapshot_id]
    result: dict[str, Any] = {"label": label, "snapshots": listing, "earlier": earlier, "older_id": None, "diff": None, "series": None}
    if not earlier:
        return result
    if older_id is None:
        older_id = earlier[0]["id"]
    elif older_id not in {item["id"] for item in earlier}:
        raise HTTPException(400, "That snapshot is not an earlier run of this search.")
    result["older_id"] = older_id

    current = load_snapshot(snapshot_id)
    diff = compare_snapshots(load_snapshot(older_id), current)
    metric = diff["metric"]
    changes = diff["changes"]
    result["diff"] = {
        "metric": metric,
        "metric_name": METRIC_NAMES.get(metric, "Value") if metric else None,
        "new": _brief(diff["new"]),
        "dropped": _brief(diff["dropped"]),
        "up": int((changes["change"] > 0).sum()) if not changes.empty else 0,
        "down": int((changes["change"] < 0).sum()) if not changes.empty else 0,
        "changes": _records(changes.head(15)),
    }

    if metric and len(listing) >= 2:
        latest = pd.DataFrame(current)
        latest["_value"] = pd.to_numeric(latest.get(metric), errors="coerce")
        top_ids = latest.dropna(subset=["_value"]).nlargest(TREND_SERIES, "_value")["id"].astype(str).tolist()
        points = metric_history(label, metric, top_ids)
        if points["collected_at"].nunique() >= 2:
            names = {str(i): str(t)[:45] for i, t in zip(latest["id"], latest["title"])}
            # Index each record to its first saved value, so records of very different size share one axis.
            points["change"] = points["value"] - points.groupby("id")["value"].transform("first")
            result["series"] = {
                "records": [{"id": i, "name": names[i]} for i in top_ids],
                "points": _records(points[["collected_at", "id", "value", "change"]]),
            }
    return result


@app.post("/api/kaggle")
def kaggle(request: KaggleRequest) -> dict[str, Any]:
    """Write a Kaggle package locally. Nothing is uploaded."""
    if HOSTED:
        raise HTTPException(403, "Kaggle packaging runs on your own computer. Run TrendForge locally to use it.")
    if not request.username.strip() or not request.slug.strip():
        raise HTTPException(400, "Enter your Kaggle username and a dataset slug first.")
    rows = load_snapshot(request.snapshot_id) if request.snapshot_id is not None else request.rows
    if not rows:
        raise HTTPException(400, "There are no records to package.")
    try:
        package = prepare_kaggle_package(rows, request.username.strip(), request.slug.strip(), request.source_label, overwrite=request.overwrite)
    except FileExistsError as exc:
        raise HTTPException(409, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    return {"path": str(package), "command": f'kaggle datasets create -p "{package}"', "records": len(rows)}


@app.get("/api/kaggle/exists")
def kaggle_exists(slug: str) -> dict[str, Any]:
    try:
        folder = package_folder(slug)
    except ValueError:
        return {"exists": False, "path": None}
    return {"exists": folder.exists() and any(folder.iterdir()), "path": str(folder)}


if WEB_DIST.exists():
    app.mount("/", StaticFiles(directory=WEB_DIST, html=True), name="web")
else:
    @app.get("/", response_class=HTMLResponse)
    def ui_not_built() -> str:
        return (
            "<h1>TrendForge API is running</h1><p>The web UI has not been built yet. "
            "Run <code>npm install</code> and <code>npm run build</code> inside <code>web/</code>, "
            "then restart <code>python server.py</code>.</p>"
        )


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host=os.getenv("HOST", "127.0.0.1"), port=int(os.getenv("PORT", "8000")))
