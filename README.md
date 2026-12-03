# TrendForge — Multi-Source Dataset Studio

**Live demo: [trendforge-ai-dataset-builder.vercel.app](https://trendforge-ai-dataset-builder.vercel.app)**

TrendForge collects point-in-time snapshots from eight public topic-search APIs, plus location-based Open-Meteo forecasts. It normalizes records into inspectable tables, optionally adds AI-generated topic labels and summaries, and prepares packages for Kaggle. Project Topic Search combines keyword-matched records from eight providers into one project-focused dataset. Every collection can be saved to local history, so TrendForge can show what changed between runs of the same search.

## What it does

- Collects records from Hacker News, GitHub, Stack Overflow, arXiv, Open Library, Wikipedia, Crossref, and PubMed.
- Collects daily location-based weather forecasts from Open-Meteo, with a forecast range of up to 16 days.
- Lets you choose source-specific filters: feed, repository qualifiers, tags, publication terms, medical research terms, or book/article searches.
- Searches across eight topic-search providers with one project or topic phrase and combines the returned real records into a single dataset.
- Normalizes results into common fields such as title, URL, author, score, and creation date while retaining source-specific fields such as GitHub stars or Stack Overflow tags. Dates from every source are converted to ISO 8601 at the precision the source provides, and duplicate records (same DOI, URL, or ID) are removed.
- Queries all eight providers in parallel for project topic search and reports which ones returned results and why any were skipped (for example, a rate limit), instead of failing silently.
- Optionally enriches titles with concise AI topic labels and summaries. AI enrichment is opt-in and uses Google Gemini (free tier available) or OpenAI with your own API key. If enrichment fails partway, the collected dataset and any labels already added are kept.
- Charts each dataset: top records by the source's real measure (points, stars, votes, citations…), breakdowns by domain, language, tag, category, or journal, records by year, AI topic counts, and temperature and precipitation for weather.
- Lets you filter the preview by text or source, download CSV or JSON, and prepare a Kaggle-ready folder with metadata, per-column descriptions, and source notes.
- Tracks searches over time: each collection is saved to a local history database, and the **Trends** tab shows which records are new, which dropped out, and whose score, stars, votes, or citations moved since an earlier snapshot, with a chart of the top records over time. `track.py` saves snapshots on a schedule.
- Collects up to 500 records per run, paging through GitHub and Stack Overflow results 100 at a time.
- Reuses results for the same search for 15 minutes to stay within public API rate limits; tick **Fetch fresh data** to bypass this.
- Keeps upload explicit: packages remain local until you run the uploader, and an existing package folder is never replaced without confirmation. Public upload requires a second explicit confirmation.

## Run locally

TrendForge has a Python backend (FastAPI) and a React web interface. You need Python 3.10 or newer and [Node.js](https://nodejs.org/) 20.19 or newer (Node is only needed to build the interface).

```powershell
git clone https://github.com/Pujitha-pitta/trendforge-ai-dataset-builder.git
cd trendforge-ai-dataset-builder
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
cd web; npm install; npm run build; cd ..
python server.py
```

Open http://127.0.0.1:8000. After the first build, `python server.py` is the only command you need. Rebuild the interface (`npm run build` in `web/`) only after changing files in `web/src`.

To work on the interface with instant reload, keep `python server.py` running and, in a second terminal, run `npm run dev` inside `web/`, then open http://localhost:5173. Requests to `/api` are forwarded to the Python server.

In the sidebar, choose a source and click **Collect dataset**. Hacker News supports top, new, best, Ask HN, Show HN, and jobs feeds. GitHub accepts repository search qualifiers such as `python stars:>1000`. Stack Overflow supports up to five semicolon-separated tags and ranking. arXiv, Open Library, Wikipedia, Crossref, and PubMed accept keyword searches. **Project topic search** distributes the requested record count across eight providers and adds the search phrase to each row. **Open-Meteo weather** accepts a city or location and returns up to 16 forecast days. Choose up to 500 records; large requests take longer and use more of each API's rate limit.

The collectors use public APIs; no source account or API key is needed for the included non-commercial workflows. GitHub's anonymous search has a low rate limit; to raise it, set `GITHUB_TOKEN` in `.env` to a GitHub personal access token (no scopes needed). The token is only sent to GitHub. Open Library describes its Search API as experimental. TrendForge waits three seconds between arXiv requests, as requested in arXiv's API manual. Open-Meteo's free API is for non-commercial use. Project topic search uses the Hacker News Search API powered by Algolia. Review all source terms and attribution requirements before publishing collected data.

### Optional AI enrichment

AI enrichment is optional. Without a key, all collection, cleaning, charts, trends, downloads, and Kaggle packaging features work; only the `ai_topic` and `ai_summary` columns stay empty.

Choose an **AI provider** in the sidebar:

| Provider | Cost | Get a key | Default model |
|---|---|---|---|
| **Gemini** (default) | Free tier; limits set by Google | [Google AI Studio](https://aistudio.google.com/apikey), with a Google account | `gemini-3.5-flash-lite` |
| **OpenAI** | Paid only (prepaid credit) | [OpenAI platform](https://platform.openai.com/api-keys) | `gpt-5-mini` |

Paste the key in the sidebar for one run, or copy `.env.example` to `.env` and set `GEMINI_API_KEY` (or `OPENAI_API_KEY`). A key from `.env` stays on the server: it is never placed in the key field or sent to the browser, so it is safe to deploy the app with one set. Keys are never written to the project files or dataset. Change the model with the **Model** field, `GEMINI_MODEL`, or `OPENAI_MODEL`; check [Gemini's model list](https://ai.google.dev/gemini-api/docs/models) for current model names.

Gemini is called through its OpenAI-compatible endpoint, which Google describes as beta. A normal run sends one request per 20 records, so it fits easily in the free tier; very large or frequent runs can hit the daily limit, which resets at midnight Pacific time. If that happens, the app keeps the dataset and any labels already added, and shows why the rest were skipped. Google's terms allow free-tier requests to be used to improve its products; TrendForge sends only public titles, domains, and short descriptions.

## Track trends over time

**Save to history** (on by default) stores each collection in `history/trendforge.db`, a local SQLite file that is git-ignored. Runs of the same search, meaning the same source and filters, are grouped together. Collect that search again later with **Fetch fresh data** ticked, and the **Trends** tab compares the new snapshot with any earlier one:

- new records and records that dropped out of the results;
- the biggest changes in the source's main number (points, stars, votes, citations, editions, or word count);
- a chart of how much the current top five records gained or lost since the first snapshot.

A cached result (the same search within 15 minutes) is not saved twice.

### Track a search on a schedule

`track.py` collects one snapshot and saves it to history, with no browser needed:

```powershell
python track.py "GitHub repositories" --query "language:python stars:>5000" --count 100
python track.py "Hacker News" --feed top --count 60
python track.py "Project topic search" --query "food waste" --count 80
```

Run `python track.py --help` for all options. To take a snapshot every day at 9:00 with Windows Task Scheduler, run this once in PowerShell from the project folder (with the virtual environment created as above):

```powershell
$project = (Get-Location).Path
$action = New-ScheduledTaskAction -Execute "$project\.venv\Scripts\python.exe" -Argument 'track.py "GitHub repositories" --query "stars:>100" --count 100' -WorkingDirectory $project
Register-ScheduledTask -TaskName "TrendForge GitHub" -Action $action -Trigger (New-ScheduledTaskTrigger -Daily -At 9am)
```

Then open the same search in the app (here: GitHub repositories, `stars:>100`, 100 records) to see the trends. The computer must be on at that time. Remove the schedule with `Unregister-ScheduledTask -TaskName "TrendForge GitHub"`.

## Prepare and upload to Kaggle

The app's **Prepare Kaggle package** button writes a CSV, metadata, and source notes under `output/<dataset-slug>/`. It does not upload anything. The metadata includes a specific title, a description with the collection date and filter, and a description and type for every column, which Kaggle shows on the dataset page. CSV columns vary by source; common fields are kept consistent, and available source-specific fields are included where relevant.

1. Review the generated CSV and metadata, and confirm the source's current terms and attribution requirements.
2. Install and configure the Kaggle CLI with your own account credentials. Never commit `kaggle.json` or API tokens.
3. Upload privately by default:

```powershell
python kaggle_upload.py output\hacker-news-top-snapshot --confirm-upload
```

For public distribution, add `--public`. The uploader then asks you to type `PUBLIC` before sending the dataset:

```powershell
python kaggle_upload.py output\hacker-news-top-snapshot --confirm-upload --public
```

Kaggle's CLI supports creating datasets from a folder containing `dataset-metadata.json` and data files. Public publication is optional; review the metadata and source terms before choosing it.

### Clean an existing snapshot for a new version

To prepare a reviewed Version 3 package from a downloaded CSV, run:

```powershell
py clean_dataset.py "C:\path\to\hacker_news_stories.csv" --username your-kaggle-username
```

The cleaner keeps story rows, excludes the reviewed sample row ID `50378228`, drops AI annotation columns when they are entirely blank, checks required fields and duplicate IDs/URLs, and adds `prepared_at_utc`. It writes a new folder under `output/hacker-news-top-snapshot-v3/` and does not upload anything. Review the output CSV before publishing it. If the Kaggle dataset already exists, publish the folder as a new version with `kaggle datasets version`, not `kaggle datasets create`.

## Dataset schema

Common fields include `id`, `type`, `title`, `url`, `domain`, `author`, `score`, `comments`, `created_at`, `text`, `ai_topic`, `ai_summary`, and `source`. `created_at` is ISO 8601 at the precision the source gives: a UTC timestamp (`2024-01-05T12:00:00+00:00`), a date (`2024-01-05`), a month (`2024-01`), or a year (`2024`). Missing detail is never invented. The meaning of `score` depends on the source: points, stars, votes, editions, word count, or citations. Project topic search also adds `project_topic`. Extra fields depend on the source: GitHub adds `stars`, `forks`, `open_issues`, `language`, and `license`; Stack Overflow adds `answers`, `views`, and `tags`; arXiv adds `categories` and `updated_at`; Open Library adds `first_publish_year`, `edition_count`, `subjects`, and `isbn`; Wikipedia adds `page_id` and `word_count`; Crossref adds `doi`, `journal`, `publisher`, and `citations`; PubMed adds `pmid`, `journal`, `doi`, and `publication_type`; Open-Meteo adds forecast date, location, temperatures, precipitation, wind speed, and weather code. A field can be blank when that API does not provide an equivalent value.

AI annotations can be imperfect. They are separate from source fields and should be checked before being used for analysis. Each run is a point-in-time snapshot; scores and comments change over time.

## Deploy a live demo

The live demo runs on [Vercel](https://vercel.com/) (free Hobby plan). Vercel detects the FastAPI app through `pyproject.toml`, runs `build_web.py` to build the interface, and redeploys on every push to `main`. To deploy your own copy, import the repository at vercel.com/new; no settings need changing. In the hosted demo, trend history is temporary and Kaggle packaging is turned off, because the server can only write to temporary storage; run TrendForge locally for those features.

The included `Dockerfile` builds the interface and runs the server in one container, so any host that runs Docker images can serve TrendForge. To run the container locally:

```powershell
docker build -t trendforge .
docker run -p 8000:8000 trendforge
```

For a free public demo on [Render](https://render.com/):

1. Push this repository to GitHub.
2. In Render, choose **New → Web Service**, connect this repository, and pick the **Free** instance type. Render detects the `Dockerfile` and sets `PORT`, which TrendForge reads.
3. Optional: under **Environment**, add `GITHUB_TOKEN`, and `GEMINI_API_KEY` (or `OPENAI_API_KEY`). The key stays on the server, but every visitor's AI runs will use it and count against your free-tier limit (or your bill, for OpenAI), so consider leaving it out of a public demo and letting visitors paste their own key.
4. Deploy, then add the app link to the top of this README.

A public deployment is shared: every visitor uses the same server, saved history, and `output/` folder. Free instances sleep when idle and their disk is temporary, so history and Kaggle packages are lost when the app restarts. Use a local copy for long-term trend tracking.

## Run the tests

The tests use fake API responses, so they run offline and never call the real services. They cover the data collectors, history, and the web API.

```powershell
pip install -r requirements-dev.txt
python -m pytest
```

GitHub Actions runs the same tests on every push and pull request, and also type-checks and builds the web interface.

## Project structure

```text
trendforge-ai-dataset-builder/
├── server.py              # FastAPI server: JSON API, and serves the built web interface
├── web/                   # React + TypeScript interface (Vite, Recharts)
│   ├── src/               # Form, table, charts, trends, Kaggle packaging
│   └── dist/              # Built interface (git-ignored; created by npm run build)
├── trendforge.py          # Source registry, API ingestion, normalization, de-duplication, AI enrichment, packaging
├── history.py             # Local snapshot history and snapshot comparison (SQLite)
├── track.py               # Saves a snapshot from the command line, for scheduled tracking
├── clean_dataset.py       # Cleans a downloaded Hacker News snapshot for a new Kaggle version
├── kaggle_upload.py       # Explicit, private-by-default Kaggle uploader
├── tests/                 # Offline tests (pytest)
├── .github/workflows/     # Runs the tests and builds the interface on GitHub Actions
├── Dockerfile             # One container: builds the interface, runs the server
├── requirements.txt
├── requirements-dev.txt   # Adds pytest and httpx
├── .env.example
├── history/               # Saved snapshots (git-ignored)
└── output/                # Generated data (git-ignored)
```

## Data source

This project uses public endpoints documented by [Hacker News](https://github.com/HackerNews/API), [Hacker News Search API by Algolia](https://hn.algolia.com/api), [GitHub REST API](https://docs.github.com/en/rest/search/search), [Stack Exchange API](https://api.stackexchange.com/docs), [arXiv API](https://info.arxiv.org/help/api/user-manual.html), [Open Library Search API](https://openlibrary.org/dev/docs/api/search), [MediaWiki Search API](https://www.mediawiki.org/wiki/API:Search/en), [Crossref REST API](https://www.crossref.org/documentation/retrieve-metadata/rest-api/), [NCBI E-utilities](https://www.ncbi.nlm.nih.gov/home/develop/api/), and [Open-Meteo Forecast and Geocoding APIs](https://open-meteo.com/en/docs). It does not scrape article pages or collect private account data.

