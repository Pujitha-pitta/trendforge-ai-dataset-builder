import { useMemo, useState } from "react";
import Charts from "./Charts";
import DataTable from "./DataTable";
import Kaggle from "./Kaggle";
import Trends from "./Trends";
import { dateSpan, download, fmtWhen, text, toCSV } from "./format";
import type { CollectResult } from "./types";
import { Alert, ExternalLink, Metric } from "./ui";

type Tab = "Table" | "Charts" | "Trends" | "Sources";

const REPO = "https://github.com/Pujitha-pitta/trendforge-ai-dataset-builder";

export default function Results({ result, hosted }: { result: CollectResult; hosted: boolean }) {
  const { rows, info, slug } = result;
  const [search, setSearch] = useState("");
  const [picked, setPicked] = useState<string[]>([]);
  const [tab, setTab] = useState<Tab>("Table");

  const sources = useMemo(() => [...new Set(rows.map((r) => text(r.source)).filter(Boolean))].sort(), [rows]);
  const shown = useMemo(() => {
    const needle = search.trim().toLowerCase();
    return rows.filter((r) => {
      if (picked.length && !picked.includes(text(r.source))) return false;
      if (!needle) return true;
      return [r.title, r.text, r.author].map(text).join(" ").toLowerCase().includes(needle);
    });
  }, [rows, search, picked]);

  const failed = info.providers.filter((p) => p.error);
  const labelled = rows.filter((r) => text(r.ai_summary)).length;
  const topics = new Set(rows.map((r) => text(r.ai_topic)).filter(Boolean)).size;
  const tabs: Tab[] = ["Table", "Charts", "Trends", ...(info.providers.length ? (["Sources"] as Tab[]) : [])];
  const suffix = shown.length === rows.length ? "" : "_filtered";

  return (
    <div className="results">
      <div className="eyebrow">
        {result.label} · built {fmtWhen(result.generated_at)}
      </div>

      {failed.length > 0 && (
        <Alert tone="warn">
          {info.providers.length - failed.length} of {info.providers.length} sources returned results. Skipped:{" "}
          {failed.map((p, i) => (
            <span key={p.provider}>
              {i > 0 && "; "}
              <strong>{p.provider}</strong>: {p.error}
            </span>
          ))}
          .
        </Alert>
      )}
      {result.ai_errors.length > 0 && (
        <Alert tone="warn">
          AI enrichment did not finish ({labelled} of {rows.length} records labelled). Your dataset was kept. Check the API key and
          model name. Details: {result.ai_errors[0]}
        </Alert>
      )}
      {result.history_error && <Alert tone="warn">{result.history_error}</Alert>}
      {info.duplicates_removed > 0 && (
        <p className="caption">Removed {info.duplicates_removed} duplicate record(s) that appeared more than once.</p>
      )}

      <div className="metrics">
        <Metric label="Records collected" value={rows.length} />
        {slug === "project_topic" ? (
          <Metric label="Sources with results" value={info.providers.filter((p) => p.records).length} />
        ) : (
          <Metric label="Distinct AI topics" value={topics} />
        )}
        <Metric label={slug === "open_meteo" ? "Forecast range" : "Date span"} value={dateSpan(rows)} />
        <Metric label="AI labelled" value={labelled ? `${labelled} / ${rows.length}` : "No"} />
      </div>

      <div className="toolbar">
        <input
          className="search"
          type="search"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          placeholder="Filter by title, text or author"
          aria-label="Filter records"
        />
        {sources.length > 1 && (
          <div className="chips" role="group" aria-label="Filter by source">
            {sources.map((s) => {
              const on = picked.includes(s);
              return (
                <button
                  key={s}
                  type="button"
                  className={on ? "chip chip-on" : "chip"}
                  aria-pressed={on}
                  onClick={() => setPicked(on ? picked.filter((x) => x !== s) : [...picked, s])}
                >
                  {s}
                </button>
              );
            })}
          </div>
        )}
      </div>
      {shown.length !== rows.length && (
        <p className="caption">
          Showing {shown.length} of {rows.length} records in the table, charts and downloads.
        </p>
      )}

      <div className="tabs" role="tablist">
        {tabs.map((t) => (
          <button key={t} type="button" role="tab" aria-selected={tab === t} className={tab === t ? "tab tab-on" : "tab"} onClick={() => setTab(t)}>
            {t}
          </button>
        ))}
        <div className="downloads">
          <button type="button" onClick={() => download(`${slug}_snapshot${suffix}.csv`, toCSV(shown), "text/csv;charset=utf-8")}>
            CSV ({shown.length})
          </button>
          <button
            type="button"
            onClick={() => download(`${slug}_snapshot${suffix}.json`, JSON.stringify(shown, null, 2), "application/json")}
          >
            JSON ({shown.length})
          </button>
        </div>
      </div>

      <div className="panel" role="tabpanel">
        {tab === "Table" && <DataTable rows={shown} />}
        {tab === "Charts" && <Charts rows={shown} slug={slug} />}
        {tab === "Trends" && <Trends snapshotId={result.snapshot_id} />}
        {tab === "Sources" && (
          <table className="sources-table">
            <thead>
              <tr>
                <th>Provider</th>
                <th className="num">Records</th>
                <th>Status</th>
              </tr>
            </thead>
            <tbody>
              {info.providers.map((p) => (
                <tr key={p.provider}>
                  <td>{p.provider}</td>
                  <td className="num">{p.records}</td>
                  <td className={p.error ? "status-skip" : "status-ok"}>{p.error ? `Skipped: ${p.error}` : "OK"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>

      {hosted ? (
        <section className="kaggle">
          <h2>Prepare for Kaggle</h2>
          <p className="caption">
            This is a live demo, so Kaggle packages aren't written here. Download the CSV above, or{" "}
            <ExternalLink href={REPO}>run TrendForge on your computer</ExternalLink> to create a ready-to-upload Kaggle package.
            Trend history in this demo is temporary.
          </p>
        </section>
      ) : (
        <Kaggle result={result} />
      )}
    </div>
  );
}
