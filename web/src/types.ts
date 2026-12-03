export type Row = Record<string, unknown>;

export interface SourceInfo {
  name: string;
  slug: string;
  max_count: number;
}

export interface Provider {
  name: string;
  default_model: string;
  key_url: string;
  has_env_key: boolean;
  paid: boolean;
}

export interface Config {
  max_records: number;
  hosted: boolean;
  sources: SourceInfo[];
  github_token: boolean;
  default_provider: string;
  providers: Provider[];
}

export interface CollectRequest {
  source: string;
  count: number;
  feed: string;
  query: string;
  tag: string;
  sort: string;
  fresh: boolean;
  save_history: boolean;
  ai: { provider: string; api_key: string; use_env_key: boolean; model: string } | null;
}

export interface ProviderReport {
  provider: string;
  records: number;
  error: string | null;
}

export interface CollectResult {
  rows: Row[];
  label: string;
  source: string;
  slug: string;
  info: { providers: ProviderReport[]; duplicates_removed: number; fetched_at: string };
  ai_errors: string[];
  snapshot_id: number | null;
  history_error: string | null;
  generated_at: string;
}

export interface Brief {
  id: string;
  title: string;
  url: string;
}

export interface SnapshotItem {
  id: number;
  collected_at: string;
  record_count: number;
}

export interface Change {
  id: string;
  title: string;
  before: number;
  after: number;
  change: number;
  change_pct: number | null;
}

export interface Trends {
  label: string;
  snapshots: SnapshotItem[];
  earlier: SnapshotItem[];
  older_id: number | null;
  diff: null | {
    metric: string | null;
    metric_name: string | null;
    new: Brief[];
    dropped: Brief[];
    up: number;
    down: number;
    changes: Change[];
  };
  series: null | {
    records: { id: string; name: string }[];
    points: { collected_at: string; id: string; value: number; change: number }[];
  };
}

export interface KagglePackage {
  path: string;
  command: string;
  records: number;
}
