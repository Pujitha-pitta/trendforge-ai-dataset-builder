"""Multi-source collection, normalization, optional AI enrichment, and export."""

from __future__ import annotations

import html
import json
import os
import re
import threading
import time
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

import pandas as pd
import requests

HN_API = "https://hacker-news.firebaseio.com/v0"
HN_SEARCH_API = "https://hn.algolia.com/api/v1/search"
GITHUB_API = "https://api.github.com"
STACK_API = "https://api.stackexchange.com/2.3"
ARXIV_API = "https://export.arxiv.org/api/query"
OPEN_LIBRARY_API = "https://openlibrary.org/search.json"
WIKIPEDIA_API = "https://en.wikipedia.org/w/api.php"
CROSSREF_API = "https://api.crossref.org/works"
NCBI_API = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils"
OPEN_METEO_GEOCODING_API = "https://geocoding-api.open-meteo.com/v1/search"
OPEN_METEO_FORECAST_API = "https://api.open-meteo.com/v1/forecast"
OUTPUT = Path(__file__).parent / "output"
HN_FEEDS = {"top", "new", "best", "ask", "show", "jobs"}
MAX_RECORDS = 500
# AI providers for the optional enrichment step. Both are called through the OpenAI SDK;
# Gemini via its OpenAI-compatible endpoint. Gemini has a free tier; OpenAI is paid only.
AI_PROVIDERS: dict[str, dict[str, Any]] = {
    "Gemini": {
        "base_url": "https://generativelanguage.googleapis.com/v1beta/openai/",
        "key_env": "GEMINI_API_KEY",
        "model_env": "GEMINI_MODEL",
        "default_model": "gemini-3.5-flash-lite",
        "key_url": "https://aistudio.google.com/apikey",
        # Gemini's compatibility layer is documented as beta and does not list JSON mode or
        # temperature, so neither is sent; the JSON is read from the reply text instead.
        "json_mode": False,
    },
    "OpenAI": {
        "base_url": None,
        "key_env": "OPENAI_API_KEY",
        "model_env": "OPENAI_MODEL",
        "default_model": "gpt-5-mini",
        "key_url": "https://platform.openai.com/api-keys",
        "json_mode": True,
    },
}
DEFAULT_AI_PROVIDER = "Gemini"
USER_AGENT = "TrendForge/2.4 (https://github.com/Pujitha-pitta/trendforge-ai-dataset-builder)"
_ARXIV_REQUEST_LOCK = threading.Lock()
_ARXIV_LAST_REQUEST = 0.0
_MONTHS = {name: index for index, name in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], start=1)}

# Plain-language descriptions used for Kaggle column metadata.
COLUMN_DESCRIPTIONS = {
    "id": "Stable record identifier, prefixed with the source name.",
    "type": "Kind of record, such as story, repository, question, paper, or book.",
    "title": "Title of the record as published by the source.",
    "url": "Link to the record on the source website.",
    "domain": "Website domain of the linked page.",
    "author": "Author, owner, or contributors (semicolon-separated when several).",
    "score": "Main popularity measure for the source (points, stars, votes, citations, editions, or word count).",
    "comments": "Number of comments, where the source provides it.",
    "created_at": "Publication or creation date in ISO 8601, at the precision the source provides (year, month, day, or UTC time).",
    "text": "Short descriptive text from the source (description, abstract, snippet, or subjects).",
    "source": "API the record was collected from.",
    "ai_topic": "Optional AI-generated topic label. Verify before use.",
    "ai_summary": "Optional AI-generated one-sentence summary. Verify before use.",
    "project_topic": "Search phrase used for project topic search.",
    "stars": "GitHub stargazer count at collection time.",
    "forks": "GitHub fork count at collection time.",
    "open_issues": "GitHub open issue count at collection time.",
    "language": "Primary programming language reported by GitHub.",
    "license": "SPDX license identifier reported by GitHub.",
    "answers": "Number of answers on the Stack Overflow question.",
    "views": "View count of the Stack Overflow question.",
    "tags": "Stack Overflow tags (semicolon-separated).",
    "categories": "arXiv subject categories (semicolon-separated).",
    "updated_at": "Last arXiv update time (ISO 8601, UTC).",
    "first_publish_year": "Year the work was first published, per Open Library.",
    "edition_count": "Number of editions listed in Open Library.",
    "subjects": "Open Library subjects (semicolon-separated, up to 12).",
    "isbn": "Up to three ISBNs (semicolon-separated).",
    "page_id": "Wikipedia page ID.",
    "word_count": "Wikipedia article word count.",
    "doi": "Digital Object Identifier.",
    "journal": "Journal or venue name.",
    "publisher": "Publisher name from Crossref.",
    "citations": "Times referenced by other works, per Crossref.",
    "pmid": "PubMed identifier.",
    "publication_type": "PubMed publication types (semicolon-separated).",
    "forecast_date": "Local date of the forecast day.",
    "location": "Matched location name.",
    "country": "Country of the matched location.",
    "latitude": "Latitude of the matched location.",
    "longitude": "Longitude of the matched location.",
    "temperature_max_c": "Daily maximum air temperature at 2 m, °C.",
    "temperature_min_c": "Daily minimum air temperature at 2 m, °C.",
    "precipitation_mm": "Daily precipitation sum, mm.",
    "wind_speed_max_kmh": "Daily maximum wind speed at 10 m, km/h.",
    "weather_code": "WMO weather interpretation code.",
}


def _get_json(url: str, *, params: dict[str, Any] | None = None, headers: dict[str, str] | None = None, timeout: int = 20) -> Any:
    request_headers = {"User-Agent": USER_AGENT}
    if headers:
        request_headers.update(headers)
    response = requests.get(url, params=params, timeout=timeout, headers=request_headers)
    response.raise_for_status()
    return response.json()


def _clean_html(value: str) -> str:
    return html.unescape(re.sub(r"<[^>]+>", " ", value or "")).strip()


def _iso_utc(timestamp: int | float | None) -> str:
    return datetime.fromtimestamp(timestamp, tz=timezone.utc).isoformat() if timestamp else ""


def normalize_date(value: Any) -> str:
    """Return an ISO 8601 date at the precision the source gives, without inventing detail.

    Full timestamps become UTC ISO timestamps; "2024 Jan 5" becomes "2024-01-05";
    "2024 Jan" becomes "2024-01"; a lone year stays "2024". Unparseable values pass through.
    """
    text = str(value or "").strip()
    if not text:
        return ""
    if "T" in text:
        try:
            parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=timezone.utc)
            return parsed.astimezone(timezone.utc).isoformat()
        except ValueError:
            return text
    iso_partial = re.fullmatch(r"(\d{4})(?:-(\d{1,2})(?:-(\d{1,2}))?)?", text)
    if iso_partial:
        year, month, day = iso_partial.groups()
    else:
        # PubMed style: "2024 Jan 5", "2024 Jan", "2024 Jan-Feb", "2023 Winter".
        loose = re.match(r"(\d{4})(?:\s+([A-Za-z]{3})[A-Za-z]*(?:\s+(\d{1,2})\b)?)?", text)
        if not loose:
            return text
        year, month_name, day = loose.groups()
        month = _MONTHS.get((month_name or "").lower())
        if month is None:
            day = None
    parts = [year]
    if month:
        parts.append(f"{int(month):02d}")
        if day:
            parts.append(f"{int(day):02d}")
    return "-".join(parts)


def dedupe_records(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Drop repeated records, matching on DOI first, then URL, then ID. Keeps the first copy."""
    seen: set[str] = set()
    unique = []
    for row in rows:
        doi = str(row.get("doi") or "").strip().lower()
        url = str(row.get("url") or "").strip().lower().rstrip("/")
        keys = {f"doi:{doi}"} if doi else set()
        # Generic URLs shared by every row (Open-Meteo) must not collapse the dataset.
        if url and row.get("type") != "weather_forecast":
            keys.add(f"url:{url}")
        keys.add(f"id:{row.get('id', '')}")
        if keys & seen:
            continue
        seen |= keys
        unique.append(row)
    return unique


def friendly_error(exc: Exception) -> str:
    """Turn a collection exception into a short message a user can act on."""
    if isinstance(exc, requests.HTTPError) and exc.response is not None:
        status = exc.response.status_code
        if status == 429:
            return "rate limit reached; wait a few minutes and try again"
        if status == 403:
            return "access refused (often a temporary rate limit); try again later"
        return f"the service returned HTTP {status}"
    if isinstance(exc, requests.Timeout):
        return "the request timed out"
    if isinstance(exc, requests.ConnectionError):
        return "could not connect"
    if isinstance(exc, ET.ParseError):
        return "the service returned an unreadable response"
    return str(exc) or exc.__class__.__name__


def _normalize_hn(item: dict[str, Any]) -> dict[str, Any]:
    link = item.get("url", "") or ""
    domain = re.sub(r"^www\.", "", requests.utils.urlparse(link).netloc.lower()) if link else "news.ycombinator.com"
    return {
        "id": item.get("id", ""),
        "type": item.get("type", "story"),
        "title": _clean_html(item.get("title", "")),
        "url": link or f"https://news.ycombinator.com/item?id={item.get('id', '')}",
        "domain": domain,
        "author": item.get("by", ""),
        "score": item.get("score", 0),
        "comments": item.get("descendants", 0),
        "created_at": _iso_utc(item.get("time")),
        "text": _clean_html(item.get("text", "")),
        "source": "Hacker News official Firebase API",
        "ai_topic": "",
        "ai_summary": "",
    }


def collect_hacker_news(feed: str = "top", count: int = 30) -> list[dict[str, Any]]:
    if feed not in HN_FEEDS:
        raise ValueError(f"Unsupported Hacker News feed: {feed}")
    ids = _get_json(f"{HN_API}/{feed}stories.json")[:count]
    rows: list[dict[str, Any]] = []
    with ThreadPoolExecutor(max_workers=10) as pool:
        futures = {pool.submit(_get_json, f"{HN_API}/item/{story_id}.json"): story_id for story_id in ids}
        for future in as_completed(futures):
            try:
                item = future.result()
                if item and not item.get("deleted") and not item.get("dead"):
                    rows.append(_normalize_hn(item))
            except requests.RequestException:
                continue
    rows.sort(key=lambda row: row["score"], reverse=True)
    return rows


def collect_hacker_news_topic(query: str, count: int) -> list[dict[str, Any]]:
    """Search Hacker News stories by a project/topic phrase via the public Algolia HN index."""
    payload = _get_json(HN_SEARCH_API, params={"query": query, "tags": "story", "hitsPerPage": count})
    rows = []
    for hit in payload.get("hits", []):
        item_id = hit.get("objectID", "")
        link = hit.get("url") or (f"https://news.ycombinator.com/item?id={item_id}" if item_id else "")
        domain = requests.utils.urlparse(link).netloc.lower() if link else "news.ycombinator.com"
        rows.append({
            "id": f"hn:{item_id}",
            "type": "story",
            "title": hit.get("title", ""),
            "url": link,
            "domain": re.sub(r"^www\.", "", domain),
            "author": hit.get("author", ""),
            "score": hit.get("points", 0),
            "comments": hit.get("num_comments", 0),
            "created_at": hit.get("created_at", ""),
            "text": "",
            "source": "Hacker News Algolia Search API",
            "ai_topic": "",
            "ai_summary": "",
        })
    return rows


def collect_github_repositories(count: int = 30, query: str = "stars:>100") -> list[dict[str, Any]]:
    query = (query or "stars:>100").strip()[:256]
    headers = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
    token = os.getenv("GITHUB_TOKEN", "").strip()
    if token:
        # Optional: raises GitHub's search rate limit well above the anonymous allowance.
        headers["Authorization"] = f"Bearer {token}"
    items: list[dict[str, Any]] = []
    page = 1
    while len(items) < count:  # GitHub returns at most 100 results per page.
        payload = _get_json(
            f"{GITHUB_API}/search/repositories",
            params={"q": query, "sort": "stars", "order": "desc", "per_page": min(100, count), "page": page},
            headers=headers,
        )
        batch = payload.get("items", [])
        items.extend(batch)
        if len(batch) < min(100, count):
            break
        page += 1
    rows = []
    for repo in items[:count]:
        rows.append({
            "id": f"github:{repo.get('full_name', repo.get('id', ''))}",
            "type": "repository",
            "title": repo.get("full_name", ""),
            "url": repo.get("html_url", ""),
            "domain": "github.com",
            "author": (repo.get("owner") or {}).get("login", ""),
            "score": repo.get("stargazers_count", 0),
            "comments": "",
            "created_at": repo.get("created_at", ""),
            "text": repo.get("description") or "",
            "source": "GitHub REST API · repository search",
            "stars": repo.get("stargazers_count", 0),
            "forks": repo.get("forks_count", 0),
            "open_issues": repo.get("open_issues_count", 0),
            "language": repo.get("language") or "",
            "license": (repo.get("license") or {}).get("spdx_id", ""),
            "ai_topic": "",
            "ai_summary": "",
        })
    return rows


def collect_stackoverflow_questions(
    count: int = 30, tag: str = "", sort: str = "votes", site: str = "stackoverflow", keyword: str = ""
) -> list[dict[str, Any]]:
    allowed_sorts = {"votes", "activity", "creation", "hot", "week", "month"}
    if keyword:
        allowed_sorts.add("relevance")
    if sort not in allowed_sorts:
        raise ValueError("Choose a supported Stack Exchange question sort.")
    tags = ";".join(part.strip() for part in tag.split(";") if part.strip())[:200]
    if len([part for part in tags.split(";") if part]) > 5:
        raise ValueError("Stack Overflow accepts at most five tags in this search.")
    params: dict[str, Any] = {"site": site, "order": "desc", "sort": sort, "pagesize": min(100, count)}
    if keyword:
        params["intitle"] = keyword[:100]
        endpoint = "search/advanced"
    else:
        if tags:
            params["tagged"] = tags
        endpoint = "questions"
    items: list[dict[str, Any]] = []
    page = 1
    while len(items) < count:  # Stack Exchange returns at most 100 results per page.
        payload = _get_json(f"{STACK_API}/{endpoint}", params={**params, "page": page})
        items.extend(payload.get("items", []))
        if not payload.get("has_more"):
            break
        page += 1
    rows = []
    for question in items[:count]:
        owner = question.get("owner") or {}
        rows.append({
            "id": f"stackoverflow:{question.get('question_id', '')}",
            "type": "question",
            "title": _clean_html(question.get("title", "")),
            "url": question.get("link", ""),
            "domain": f"{site}.com",
            "author": owner.get("display_name", ""),
            "score": question.get("score", 0),
            "comments": "",
            "created_at": _iso_utc(question.get("creation_date")),
            "text": "",
            "source": f"Stack Exchange API · {site}",
            "answers": question.get("answer_count", 0),
            "views": question.get("view_count", 0),
            "tags": ";".join(question.get("tags", [])),
            "ai_topic": "",
            "ai_summary": "",
        })
    return rows


def collect_arxiv_papers(count: int = 30, query: str = "machine learning") -> list[dict[str, Any]]:
    """Search arXiv's public Atom API and normalize paper metadata."""
    terms = re.findall(r"[\w.-]+", (query or "machine learning"), flags=re.UNICODE)
    if not terms:
        raise ValueError("Enter at least one search term for arXiv.")
    search_query = " AND ".join(f"all:{term}" for term in terms[:8])
    global _ARXIV_LAST_REQUEST
    with _ARXIV_REQUEST_LOCK:
        wait_seconds = 3 - (time.monotonic() - _ARXIV_LAST_REQUEST)
        if wait_seconds > 0:
            time.sleep(wait_seconds)
        response = requests.get(
            ARXIV_API,
            params={"search_query": search_query, "start": 0, "max_results": count, "sortBy": "relevance", "sortOrder": "descending"},
            timeout=30,
            headers={"User-Agent": USER_AGENT},
        )
        _ARXIV_LAST_REQUEST = time.monotonic()
    response.raise_for_status()
    root = ET.fromstring(response.content)
    ns = {"atom": "http://www.w3.org/2005/Atom", "arxiv": "http://arxiv.org/schemas/atom"}
    rows = []
    for entry in root.findall("atom:entry", ns):
        identifier = (entry.findtext("atom:id", default="", namespaces=ns) or "").strip()
        authors = [node.text.strip() for node in entry.findall("atom:author/atom:name", ns) if node.text]
        categories = [node.get("term", "") for node in entry.findall("atom:category", ns)]
        rows.append({
            "id": f"arxiv:{identifier.rsplit('/', 1)[-1]}",
            "type": "paper",
            "title": " ".join((entry.findtext("atom:title", default="", namespaces=ns) or "").split()),
            "url": identifier.replace("http://", "https://", 1),
            "domain": "arxiv.org",
            "author": "; ".join(authors),
            "score": "",
            "comments": "",
            "created_at": entry.findtext("atom:published", default="", namespaces=ns),
            "text": " ".join((entry.findtext("atom:summary", default="", namespaces=ns) or "").split()),
            "source": "arXiv public Atom API",
            "categories": ";".join(categories),
            "updated_at": entry.findtext("atom:updated", default="", namespaces=ns),
            "ai_topic": "",
            "ai_summary": "",
        })
    return rows


def collect_open_library_books(count: int = 30, query: str = "science") -> list[dict[str, Any]]:
    """Search Open Library's public works search API."""
    query = (query or "science").strip()[:200]
    if not query:
        raise ValueError("Enter a book search term.")
    payload = _get_json(
        OPEN_LIBRARY_API,
        params={
            "q": query,
            "limit": count,
            "fields": "key,title,author_name,first_publish_year,edition_count,subject,isbn",
        },
    )
    rows = []
    for book in payload.get("docs", []):
        key = book.get("key", "")
        rows.append({
            "id": f"openlibrary:{key.rsplit('/', 1)[-1]}",
            "type": "book",
            "title": book.get("title", ""),
            "url": f"https://openlibrary.org{key}" if key else "",
            "domain": "openlibrary.org",
            "author": "; ".join(book.get("author_name", [])),
            "score": book.get("edition_count", ""),
            "comments": "",
            "created_at": "",
            "text": "; ".join((book.get("subject") or [])[:12]),
            "source": "Open Library Search API",
            "first_publish_year": book.get("first_publish_year", ""),
            "edition_count": book.get("edition_count", ""),
            "subjects": ";".join((book.get("subject") or [])[:12]),
            "isbn": ";".join((book.get("isbn") or [])[:3]),
            "ai_topic": "",
            "ai_summary": "",
        })
    return rows


def collect_wikipedia_articles(count: int = 30, query: str = "science") -> list[dict[str, Any]]:
    """Search English Wikipedia pages with the MediaWiki Action API."""
    query = (query or "").strip()[:200]
    if not query:
        raise ValueError("Enter a Wikipedia search term.")
    payload = _get_json(
        WIKIPEDIA_API,
        params={"action": "query", "list": "search", "srsearch": query, "srlimit": count, "srprop": "snippet|timestamp", "format": "json", "formatversion": 2},
    )
    rows = []
    for page in payload.get("query", {}).get("search", []):
        page_id = page.get("pageid", "")
        rows.append({
            "id": f"wikipedia:{page_id}",
            "type": "article",
            "title": page.get("title", ""),
            "url": f"https://en.wikipedia.org/?curid={page_id}" if page_id else "",
            "domain": "en.wikipedia.org",
            "author": "",
            "score": page.get("wordcount", ""),
            "comments": "",
            "created_at": page.get("timestamp", ""),
            "text": _clean_html(page.get("snippet", "")),
            "source": "Wikipedia MediaWiki Search API",
            "page_id": page_id,
            "word_count": page.get("wordcount", ""),
            "ai_topic": "",
            "ai_summary": "",
        })
    return rows


def collect_crossref_works(count: int = 30, query: str = "science") -> list[dict[str, Any]]:
    """Search Crossref's public scholarly metadata."""
    query = (query or "").strip()[:200]
    if not query:
        raise ValueError("Enter a Crossref search term.")
    payload = _get_json(
        CROSSREF_API,
        params={
            "query.bibliographic": query,
            "rows": count,
            "select": "DOI,title,author,published,URL,type,container-title,is-referenced-by-count,subject,publisher",
        },
    )
    rows = []
    for work in payload.get("message", {}).get("items", []):
        title = (work.get("title") or [""])[0]
        authors = [" ".join(part for part in (author.get("given"), author.get("family")) if part) for author in work.get("author", [])]
        date_parts = (work.get("published") or {}).get("date-parts", [[]])[0]
        published = "-".join(f"{part:02d}" if index > 0 else str(part) for index, part in enumerate(date_parts))
        doi = work.get("DOI", "")
        rows.append({
            "id": f"crossref:{doi or work.get('URL', '')}",
            "type": work.get("type", "work"),
            "title": title,
            "url": work.get("URL", ""),
            "domain": "doi.org" if doi else "",
            "author": "; ".join(authors),
            "score": work.get("is-referenced-by-count", ""),
            "comments": "",
            "created_at": published,
            "text": "; ".join((work.get("subject") or [])[:10]),
            "source": "Crossref REST API",
            "doi": doi,
            "journal": "; ".join(work.get("container-title") or []),
            "publisher": work.get("publisher", ""),
            "citations": work.get("is-referenced-by-count", ""),
            "ai_topic": "",
            "ai_summary": "",
        })
    return rows


def collect_pubmed_articles(count: int = 30, query: str = "health") -> list[dict[str, Any]]:
    """Search PubMed using NCBI E-utilities without requiring an API key."""
    query = (query or "").strip()[:200]
    if not query:
        raise ValueError("Enter a PubMed search term.")
    search = _get_json(f"{NCBI_API}/esearch.fcgi", params={"db": "pubmed", "term": query, "retmax": count, "retmode": "json"})
    ids = search.get("esearchresult", {}).get("idlist", [])
    if not ids:
        return []
    result: dict[str, Any] = {}
    for start in range(0, len(ids), 200):  # Keep each summary request's URL a safe length.
        chunk = ids[start:start + 200]
        summary = _get_json(f"{NCBI_API}/esummary.fcgi", params={"db": "pubmed", "id": ",".join(chunk), "retmode": "json"})
        result.update({key: value for key, value in summary.get("result", {}).items() if key != "uids"})
    rows = []
    for pmid in ids:
        article = result.get(pmid)
        if not article or "error" in article:
            continue
        authors = [author.get("name", "") for author in article.get("authors", [])]
        article_ids = article.get("articleids", [])
        doi = next((item.get("value", "") for item in article_ids if item.get("idtype") == "doi"), "")
        rows.append({
            "id": f"pubmed:{pmid}",
            "type": "medical_article",
            "title": _clean_html(article.get("title", "")),
            "url": f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/",
            "domain": "pubmed.ncbi.nlm.nih.gov",
            "author": "; ".join(authors),
            "score": "",
            "comments": "",
            "created_at": article.get("pubdate", ""),
            "text": article.get("fulljournalname", ""),
            "source": "NCBI PubMed E-utilities",
            "pmid": pmid,
            "journal": article.get("fulljournalname", ""),
            "doi": doi,
            "publication_type": ";".join(article.get("pubtype") or []),
            "ai_topic": "",
            "ai_summary": "",
        })
    return rows


def collect_open_meteo_forecast(count: int = 7, location: str = "") -> list[dict[str, Any]]:
    """Geocode a location and collect up to 16 days of daily forecast data."""
    location = (location or "").strip()[:120]
    if not location:
        raise ValueError("Enter a city or location for the weather forecast.")
    geocode = _get_json(OPEN_METEO_GEOCODING_API, params={"name": location, "count": 1, "language": "en", "format": "json"})
    places = geocode.get("results", [])
    if not places:
        raise ValueError(f"No location matched '{location}'. Try adding a country name.")
    place = places[0]
    forecast_days = max(1, min(count, 16))
    forecast = _get_json(
        OPEN_METEO_FORECAST_API,
        params={
            "latitude": place["latitude"], "longitude": place["longitude"],
            "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_sum,wind_speed_10m_max",
            "forecast_days": forecast_days, "timezone": "auto",
        },
    )
    daily = forecast.get("daily", {})
    descriptions = {0: "Clear", 1: "Mainly clear", 2: "Partly cloudy", 3: "Overcast", 45: "Fog", 48: "Rime fog", 51: "Light drizzle", 53: "Drizzle", 55: "Dense drizzle", 61: "Light rain", 63: "Rain", 65: "Heavy rain", 71: "Light snow", 73: "Snow", 75: "Heavy snow", 80: "Rain showers", 81: "Rain showers", 82: "Heavy rain showers", 95: "Thunderstorm", 96: "Thunderstorm with hail", 99: "Thunderstorm with heavy hail"}
    rows = []
    for index, forecast_date in enumerate(daily.get("time", [])):
        weather_code = (daily.get("weather_code") or [None] * len(daily["time"]))[index]
        tmax = (daily.get("temperature_2m_max") or [None] * len(daily["time"]))[index]
        tmin = (daily.get("temperature_2m_min") or [None] * len(daily["time"]))[index]
        precipitation = (daily.get("precipitation_sum") or [None] * len(daily["time"]))[index]
        wind = (daily.get("wind_speed_10m_max") or [None] * len(daily["time"]))[index]
        rows.append({
            "id": f"open-meteo:{place['latitude']},{place['longitude']}:{forecast_date}",
            "type": "weather_forecast",
            "title": f"Forecast for {place.get('name', location)} on {forecast_date}",
            "url": "https://open-meteo.com/",
            "domain": "open-meteo.com",
            "author": "",
            "score": "",
            "comments": "",
            "created_at": "",
            "text": descriptions.get(weather_code, "Weather forecast"),
            "source": "Open-Meteo Forecast API",
            "forecast_date": forecast_date,
            "location": place.get("name", location),
            "country": place.get("country", ""),
            "latitude": place.get("latitude"),
            "longitude": place.get("longitude"),
            "temperature_max_c": tmax,
            "temperature_min_c": tmin,
            "precipitation_mm": precipitation,
            "wind_speed_max_kmh": wind,
            "weather_code": weather_code,
            "ai_topic": "",
            "ai_summary": "",
        })
    return rows


TOPIC_PROVIDERS = ["Hacker News", "GitHub", "Stack Overflow", "arXiv", "Open Library", "Wikipedia", "Crossref", "PubMed"]


def _collect_project_topic(topic: str, count: int) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Query every topic provider in parallel; return combined rows and a per-provider report."""
    collectors = {
        "Hacker News": lambda n: collect_hacker_news_topic(topic, n),
        "GitHub": lambda n: collect_github_repositories(n, topic),
        "Stack Overflow": lambda n: collect_stackoverflow_questions(n, sort="relevance", keyword=topic),
        "arXiv": lambda n: collect_arxiv_papers(n, topic),
        "Open Library": lambda n: collect_open_library_books(n, topic),
        "Wikipedia": lambda n: collect_wikipedia_articles(n, topic),
        "Crossref": lambda n: collect_crossref_works(n, topic),
        "PubMed": lambda n: collect_pubmed_articles(n, topic),
    }
    per_provider, extra = divmod(count, len(TOPIC_PROVIDERS))
    results: dict[str, tuple[list[dict[str, Any]], str]] = {}
    with ThreadPoolExecutor(max_workers=len(TOPIC_PROVIDERS)) as pool:
        futures = {
            pool.submit(collectors[name], per_provider + (1 if index < extra else 0)): name
            for index, name in enumerate(TOPIC_PROVIDERS)
        }
        for future in as_completed(futures):
            name = futures[future]
            try:
                results[name] = (future.result(), "")
            except Exception as exc:  # One failing provider must not sink the others.
                results[name] = ([], friendly_error(exc))
    combined: list[dict[str, Any]] = []
    report = []
    for name in TOPIC_PROVIDERS:  # Keep a stable provider order regardless of finish order.
        hits, error = results[name]
        for row in hits:
            row["project_topic"] = topic
        combined.extend(hits)
        report.append({"provider": name, "records": len(hits), "error": error})
    return combined, report


def _project_topic(count: int, params: dict[str, str]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    topic = (params["query"] or "").strip()
    if not topic:
        raise ValueError("Enter a project name or topic to search.")
    rows, providers = _collect_project_topic(topic, count)
    if not rows:
        failures = "; ".join(f"{p['provider']}: {p['error']}" for p in providers if p["error"])
        raise ValueError("No records were returned. Check the topic and try again." + (f" ({failures})" if failures else ""))
    return rows, providers


@dataclass(frozen=True)
class SourceSpec:
    """How to collect one data source.

    ``collect(count, params)`` returns ``(rows, provider_report)``; ``describe(count, params)``
    gives the filter part of the snapshot label. ``params`` holds feed, query, tag, and sort.
    """

    slug: str
    collect: Callable[[int, dict[str, str]], tuple[list[dict[str, Any]], list[dict[str, Any]]]]
    describe: Callable[[int, dict[str, str]], str]
    max_count: int = MAX_RECORDS


def _rows(collector: Callable[[int, dict[str, str]], list[dict[str, Any]]]):
    """Adapt a single-provider collector to the (rows, provider_report) shape."""
    return lambda count, params: (collector(count, params), [])


# Display name -> how to collect it. Order here is the order shown in the app.
# Lambdas look collectors up at call time, so tests can replace them with fakes.
SOURCE_REGISTRY: dict[str, SourceSpec] = {
    "Hacker News": SourceSpec(
        "hacker_news", _rows(lambda n, p: collect_hacker_news(p["feed"], n)), lambda n, p: p["feed"]),
    "GitHub repositories": SourceSpec(
        "github", _rows(lambda n, p: collect_github_repositories(n, p["query"])), lambda n, p: p["query"] or "stars:>100"),
    "Stack Overflow questions": SourceSpec(
        "stackoverflow", _rows(lambda n, p: collect_stackoverflow_questions(n, p["tag"], p["sort"])),
        lambda n, p: f"{p['tag'] or 'all tags'} · {p['sort']}"),
    "arXiv papers": SourceSpec(
        "arxiv", _rows(lambda n, p: collect_arxiv_papers(n, p["query"])), lambda n, p: p["query"] or "machine learning"),
    "Open Library books": SourceSpec(
        "open_library", _rows(lambda n, p: collect_open_library_books(n, p["query"])), lambda n, p: p["query"] or "science"),
    "Project topic search": SourceSpec("project_topic", _project_topic, lambda n, p: (p["query"] or "").strip()),
    "Wikipedia articles": SourceSpec(
        "wikipedia", _rows(lambda n, p: collect_wikipedia_articles(n, p["query"])), lambda n, p: p["query"]),
    "Crossref works": SourceSpec(
        "crossref", _rows(lambda n, p: collect_crossref_works(n, p["query"])), lambda n, p: p["query"]),
    "PubMed articles": SourceSpec(
        "pubmed", _rows(lambda n, p: collect_pubmed_articles(n, p["query"])), lambda n, p: p["query"]),
    "Open-Meteo weather": SourceSpec(
        "open_meteo", _rows(lambda n, p: collect_open_meteo_forecast(n, p["query"])),
        lambda n, p: f"{p['query']} · {n} days", max_count=16),
}
SOURCES = {name: spec.slug for name, spec in SOURCE_REGISTRY.items()}


def collect_dataset(
    source: str, count: int, *, feed: str = "top", query: str = "stars:>100", tag: str = "", sort: str = "votes"
) -> tuple[list[dict[str, Any]], str, dict[str, Any]]:
    """Collect from a selected service.

    Returns the records, a label for this snapshot, and collection info:
    ``providers`` (per-provider records/error, for project topic search),
    ``duplicates_removed``, and ``fetched_at`` (UTC time the APIs were called).
    """
    spec = SOURCE_REGISTRY.get(source)
    if spec is None:
        raise ValueError(f"Unsupported source: {source}")
    if not 1 <= count <= MAX_RECORDS:
        raise ValueError(f"Count must be between 1 and {MAX_RECORDS}.")
    count = min(count, spec.max_count)
    params = {"feed": feed, "query": query, "tag": tag, "sort": sort}
    fetched_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    rows, providers = spec.collect(count, params)
    label = f"{source} · {spec.describe(count, params)}"

    for row in rows:
        row["created_at"] = normalize_date(row.get("created_at"))
        if "updated_at" in row:
            row["updated_at"] = normalize_date(row["updated_at"])
    unique = dedupe_records(rows)
    return unique, label, {"providers": providers, "duplicates_removed": len(rows) - len(unique), "fetched_at": fetched_at}


def _parse_ai_items(text: str) -> list[Any]:
    """Read the {"items": [...]} object from a model reply, tolerating code fences or extra text."""
    text = (text or "").strip()
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        start, end = text.find("{"), text.rfind("}")
        if start == -1 or end <= start:
            raise ValueError("The AI reply did not contain JSON.") from None
        data = json.loads(text[start:end + 1])
    items = data.get("items", []) if isinstance(data, dict) else []
    return items if isinstance(items, list) else []


def enrich_with_ai(
    rows: list[dict[str, Any]], api_key: str, model: str, provider: str = "OpenAI"
) -> tuple[list[dict[str, Any]], list[str]]:
    """Add optional concise topic labels and summaries, keyed to stable record IDs.

    ``provider`` is a key of ``AI_PROVIDERS`` ("Gemini" or "OpenAI"). Labels are written
    into ``rows`` batch by batch, so a failure keeps every label added before it.
    Returns the rows and a list of error messages (empty on success).
    """
    from openai import OpenAI

    settings = AI_PROVIDERS.get(provider)
    if settings is None:
        raise ValueError(f"Unsupported AI provider: {provider}")
    client_kwargs: dict[str, Any] = {"api_key": api_key}
    if settings["base_url"]:
        client_kwargs["base_url"] = settings["base_url"]
    client = OpenAI(**client_kwargs)
    model = (model or settings["default_model"]).strip()
    options: dict[str, Any] = {}
    if settings["json_mode"]:
        options["response_format"] = {"type": "json_object"}
        # Reasoning models (gpt-5 family, o-series) reject a custom temperature.
        if not re.match(r"(gpt-5|o\d)", model):
            options["temperature"] = 0
    errors: list[str] = []
    succeeded = 0
    for start in range(0, len(rows), 20):
        batch = rows[start:start + 20]
        payload = [{"id": row["id"], "title": row["title"], "domain": row["domain"], "text": str(row.get("text", ""))[:400]} for row in batch]
        try:
            response = client.chat.completions.create(
                model=model,
                **options,
                messages=[
                    {"role": "system", "content": 'Classify each public dataset record using only its title, domain, and supplied text. Return only JSON, exactly as {"items":[{"id":"stable-id","topic":"short category","summary":"one factual sentence"}]}. Do not infer facts. Keep topic under 4 words and summary under 25 words.'},
                    {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
                ],
            )
            annotations = _parse_ai_items(response.choices[0].message.content or "{}")
        except Exception as exc:
            errors.append(f"records {start + 1}–{start + len(batch)}: {exc}")
            if not succeeded:
                break  # The first batch failing usually means a bad key or model; don't repeat it.
            continue
        succeeded += 1
        by_id = {str(item.get("id")): item for item in annotations if isinstance(item, dict)}
        for row in batch:
            annotation = by_id.get(str(row["id"]), {})
            row["ai_topic"] = str(annotation.get("topic", ""))[:80]
            row["ai_summary"] = str(annotation.get("summary", ""))[:300]
    return rows, errors


def slugify(slug: str) -> str:
    return re.sub(r"[^a-z0-9-]+", "-", (slug or "").lower()).strip("-")


def package_folder(slug: str) -> Path:
    """Where a Kaggle package for this slug is written."""
    safe_slug = slugify(slug)
    if not safe_slug:
        raise ValueError("Please enter a valid dataset slug.")
    return OUTPUT / safe_slug


def _kaggle_type(series: pd.Series) -> str:
    if pd.api.types.is_bool_dtype(series):
        return "boolean"
    if pd.api.types.is_integer_dtype(series):
        return "integer"
    if pd.api.types.is_float_dtype(series):
        return "numeric"
    return "string"


def prepare_kaggle_package(
    rows: list[dict[str, Any]], username: str, slug: str, source_label: str, *, overwrite: bool = False
) -> Path:
    """Write CSV and editable Kaggle metadata locally. Never uploads data.

    Raises FileExistsError if the package folder already exists, unless ``overwrite`` is set.
    """
    folder = package_folder(slug)
    if folder.exists() and any(folder.iterdir()) and not overwrite:
        raise FileExistsError(f"A package already exists at {folder}.")
    folder.mkdir(parents=True, exist_ok=True)
    frame = pd.DataFrame(rows)
    frame.to_csv(folder / "dataset.csv", index=False, encoding="utf-8")
    source_name, _, detail = source_label.partition(" · ")
    title = f"{source_name}: {detail.split(' · ')[0]}" if detail else f"{source_name} Snapshot"
    if len(title) > 50:  # Kaggle titles must be 6–50 characters.
        title = title[:49].rstrip() + "…"
    collected = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    sources = ", ".join(sorted(frame["source"].dropna().astype(str).unique())) if "source" in frame else source_name
    description = (
        f"A point-in-time snapshot of {len(frame)} records, collected on {collected} (UTC) with TrendForge.\n\n"
        f"**Filter:** {source_label}\n\n**Collected from:** {sources}\n\n"
        "Scores, stars, and comment counts change over time; treat each value as of the collection date. "
        "`created_at` uses ISO 8601 at the precision each source provides. "
        "`ai_topic` and `ai_summary` are optional AI-generated annotations and should be verified before use.\n\n"
        "Review each source's terms and attribution requirements before redistribution."
    )
    fields = [
        {"name": column, "description": COLUMN_DESCRIPTIONS.get(column, ""), "type": _kaggle_type(frame[column])}
        for column in frame.columns
    ]
    metadata = {
        "title": title,
        "id": f"{username}/{folder.name}",
        "licenses": [{"name": "other"}],
        "description": description,
        "resources": [{"path": "dataset.csv", "description": f"{source_label} snapshot", "schema": {"fields": fields}}],
    }
    (folder / "dataset-metadata.json").write_text(json.dumps(metadata, indent=2, ensure_ascii=False), encoding="utf-8")
    (folder / "README.txt").write_text(
        f"Source: {source_name}\nSnapshot filter: {source_label}\nRows: {len(frame)}\nCollected: {collected} (UTC)\n"
        "AI topic and summary columns are generated annotations when enabled; verify before reuse.\n"
        "Review the source terms and attribution requirements before making this dataset public.\n",
        encoding="utf-8",
    )
    return folder

