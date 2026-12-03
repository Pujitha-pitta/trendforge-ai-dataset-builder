/** Per-source form fields and chart settings, keyed by the source slug from /api/config. */

export interface QueryField {
  label: string;
  placeholder?: string;
  initial?: string;
  help?: string;
  required?: boolean;
}

export interface SourceForm {
  caption: string;
  query?: QueryField;
  feed?: boolean;
  stackoverflow?: boolean;
  days?: boolean;
}

export const HN_FEEDS = ["top", "new", "best", "ask", "show", "jobs"];
export const SO_SORTS = ["votes", "activity", "creation", "hot", "week", "month"];

export const SOURCE_FORMS: Record<string, SourceForm> = {
  hacker_news: { caption: "Uses the official Hacker News Firebase API.", feed: true },
  github: {
    caption: "Uses GitHub's public repository search API.",
    query: { label: "Repository search", initial: "stars:>100", help: "GitHub search qualifiers work, for example: python stars:>1000" },
  },
  stackoverflow: { caption: "Uses the public Stack Exchange API for Stack Overflow questions.", stackoverflow: true },
  arxiv: {
    caption: "Uses arXiv's public Atom API to search research papers.",
    query: { label: "Paper search", initial: "machine learning", help: "Searches titles, abstracts and metadata." },
  },
  open_library: {
    caption: "Uses Open Library's public Search API.",
    query: { label: "Book search", initial: "science", help: "Searches titles, authors and catalog metadata." },
  },
  project_topic: {
    caption: "Searches all eight topic-search providers at once and combines matching records.",
    query: { label: "Project name or topic", placeholder: "e.g. food waste, health tracking", required: true },
  },
  wikipedia: {
    caption: "Searches English Wikipedia article titles and snippets.",
    query: { label: "Article search", placeholder: "e.g. renewable energy", required: true },
  },
  crossref: {
    caption: "Searches scholarly metadata, including DOI, authors, venue and citations.",
    query: { label: "Publication search", placeholder: "e.g. battery recycling", required: true },
  },
  pubmed: {
    caption: "Searches PubMed article metadata through NCBI E-utilities.",
    query: { label: "Medical research search", placeholder: "e.g. sleep and memory", required: true },
  },
  open_meteo: {
    caption: "Uses public geocoding and daily forecast APIs. No key needed for non-commercial use.",
    query: { label: "City or location", placeholder: "e.g. Stockholm, Sweden", required: true },
    days: true,
  },
};

/** What "score" means for each single source, so chart titles name the real measure. */
export const SCORE_LABELS: Record<string, string> = {
  hacker_news: "Points",
  github: "Stars",
  stackoverflow: "Votes",
  open_library: "Editions",
  wikipedia: "Words",
  crossref: "Citations",
};

/** The most useful categorical breakdown per source; `list` means the column holds a ";" list. */
export const BREAKDOWNS: Record<string, { column: string; list: boolean; title: string }> = {
  hacker_news: { column: "domain", list: false, title: "Top linked domains" },
  github: { column: "language", list: false, title: "Repositories by language" },
  stackoverflow: { column: "tags", list: true, title: "Most common tags" },
  arxiv: { column: "categories", list: true, title: "Most common arXiv categories" },
  open_library: { column: "subjects", list: true, title: "Most common subjects" },
  crossref: { column: "journal", list: false, title: "Top journals" },
  pubmed: { column: "journal", list: false, title: "Top journals" },
  project_topic: { column: "source", list: false, title: "Records by source" },
};
