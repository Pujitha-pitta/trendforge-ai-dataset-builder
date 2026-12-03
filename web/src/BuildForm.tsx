import { useState, type FormEvent } from "react";
import { HN_FEEDS, SO_SORTS, SOURCE_FORMS } from "./sources";
import type { CollectRequest, Config } from "./types";
import { ExternalLink, Spinner } from "./ui";

interface Props {
  config: Config;
  loading: boolean;
  onSubmit: (body: CollectRequest) => void;
}

export default function BuildForm({ config, loading, onSubmit }: Props) {
  const [sourceName, setSourceName] = useState(config.sources[0].name);
  const source = config.sources.find((s) => s.name === sourceName) ?? config.sources[0];
  const form = SOURCE_FORMS[source.slug] ?? { caption: "" };

  // Queries are kept per source, so switching sources doesn't lose what was typed.
  const [queries, setQueries] = useState<Record<string, string>>(() =>
    Object.fromEntries(Object.entries(SOURCE_FORMS).map(([slug, f]) => [slug, f.query?.initial ?? ""])),
  );
  const query = queries[source.slug] ?? "";
  const [feed, setFeed] = useState("top");
  const [tag, setTag] = useState("");
  const [sort, setSort] = useState("votes");
  const [count, setCount] = useState(30);
  const [days, setDays] = useState(7);
  const [fresh, setFresh] = useState(false);
  const [saveHistory, setSaveHistory] = useState(true);

  const [providerName, setProviderName] = useState(config.default_provider);
  const provider = config.providers.find((p) => p.name === providerName) ?? config.providers[0];
  const [keys, setKeys] = useState<Record<string, string>>({});
  const [useEnv, setUseEnv] = useState<Record<string, boolean>>({});
  const [models, setModels] = useState<Record<string, string>>(() =>
    Object.fromEntries(config.providers.map((p) => [p.name, p.default_model])),
  );
  const apiKey = keys[provider.name] ?? "";
  const useEnvKey = provider.has_env_key && (useEnv[provider.name] ?? true);
  const aiOn = apiKey.trim() !== "" || useEnvKey;

  const missingQuery = form.query?.required && !query.trim();
  const isDays = form.days === true;

  function submit(event: FormEvent) {
    event.preventDefault();
    if (missingQuery) return;
    onSubmit({
      source: source.name,
      count: isDays ? Math.min(days, source.max_count) : count,
      feed,
      query: query.trim(),
      tag: tag.trim(),
      sort,
      fresh,
      save_history: saveHistory,
      ai: aiOn ? { provider: provider.name, api_key: apiKey.trim(), use_env_key: useEnvKey, model: models[provider.name] ?? "" } : null,
    });
    setFresh(false);
  }

  return (
    <form className="form" onSubmit={submit}>
      <h2>Build a dataset</h2>

      <label className="field">
        <span>Data source</span>
        <select value={sourceName} onChange={(e) => setSourceName(e.target.value)}>
          {config.sources.map((s) => (
            <option key={s.slug}>{s.name}</option>
          ))}
        </select>
      </label>

      {form.feed && (
        <label className="field">
          <span>Hacker News feed</span>
          <select value={feed} onChange={(e) => setFeed(e.target.value)}>
            {HN_FEEDS.map((f) => (
              <option key={f}>{f}</option>
            ))}
          </select>
        </label>
      )}

      {form.query && (
        <label className="field">
          <span>{form.query.label}</span>
          <input
            value={query}
            placeholder={form.query.placeholder}
            onChange={(e) => setQueries({ ...queries, [source.slug]: e.target.value })}
            aria-required={form.query.required}
          />
          {form.query.help && <small>{form.query.help}</small>}
        </label>
      )}

      {form.stackoverflow && (
        <>
          <label className="field">
            <span>Tags (optional)</span>
            <input value={tag} placeholder="python; pandas" onChange={(e) => setTag(e.target.value)} />
            <small>Separate tags with semicolons. Every tag must match.</small>
          </label>
          <label className="field">
            <span>Question ranking</span>
            <select value={sort} onChange={(e) => setSort(e.target.value)}>
              {SO_SORTS.map((s) => (
                <option key={s}>{s}</option>
              ))}
            </select>
          </label>
        </>
      )}

      <p className="caption">
        {form.caption}
        {source.slug === "github" &&
          (config.github_token
            ? " Using the GitHub token from your .env file."
            : " Anonymous requests have a low rate limit; set GITHUB_TOKEN in .env to raise it.")}
      </p>

      {isDays ? (
        <label className="field">
          <span>
            Forecast days <output>{days}</output>
          </span>
          <input type="range" min={1} max={source.max_count} value={days} onChange={(e) => setDays(Number(e.target.value))} />
        </label>
      ) : (
        <label className="field">
          <span>
            Number of records <output>{count}</output>
          </span>
          <input
            type="range"
            min={10}
            max={config.max_records}
            step={10}
            value={count}
            onChange={(e) => setCount(Number(e.target.value))}
          />
          <small>
            {count > 100
              ? "Large requests take longer and use more of each API's rate limit. Duplicates are removed."
              : `Up to ${config.max_records} records. Duplicates are removed.`}
          </small>
        </label>
      )}

      <label className="check">
        <input type="checkbox" checked={fresh} onChange={(e) => setFresh(e.target.checked)} />
        <span>
          Fetch fresh data
          <small>The same search within 15 minutes reuses earlier results unless this is ticked.</small>
        </span>
      </label>
      <label className="check">
        <input type="checkbox" checked={saveHistory} onChange={(e) => setSaveHistory(e.target.checked)} />
        <span>
          Save to history
          <small>
            {config.hosted
              ? "Keeps this snapshot for a while so Trends can compare it with later runs. History in this demo is temporary."
              : "Keeps this snapshot on this computer so Trends can compare it with later runs."}
          </small>
        </span>
      </label>

      <details className="ai">
        <summary>
          AI enrichment <span className={aiOn ? "pill pill-on" : "pill"}>{aiOn ? provider.name : "Off"}</span>
        </summary>
        <label className="field">
          <span>AI provider</span>
          <select value={providerName} onChange={(e) => setProviderName(e.target.value)}>
            {config.providers.map((p) => (
              <option key={p.name} value={p.name}>
                {p.name} {p.paid ? "(paid)" : "(free tier)"}
              </option>
            ))}
          </select>
        </label>
        <label className="field">
          <span>{provider.name} API key (optional)</span>
          <input
            type="password"
            autoComplete="off"
            spellCheck={false}
            value={apiKey}
            placeholder={useEnvKey ? "Using the key from .env" : "Paste a key to enable AI labels"}
            onChange={(e) => setKeys({ ...keys, [provider.name]: e.target.value })}
          />
          <small>Sent only with this request and never saved. Without a key you still get the full dataset.</small>
        </label>
        {provider.has_env_key && (
          <label className="check">
            <input
              type="checkbox"
              checked={useEnvKey}
              onChange={(e) => setUseEnv({ ...useEnv, [provider.name]: e.target.checked })}
            />
            <span>Use the key from my .env file</span>
          </label>
        )}
        <label className="field">
          <span>Model</span>
          <input
            value={models[provider.name] ?? ""}
            onChange={(e) => setModels({ ...models, [provider.name]: e.target.value })}
            spellCheck={false}
          />
        </label>
        <p className="caption">
          Adds a short topic label and one-line summary to each record.{" "}
          {provider.paid ? (
            <>
              Get a key at <ExternalLink href={provider.key_url}>{provider.name}</ExternalLink>; API use is paid.
            </>
          ) : (
            <>
              Get a free key at <ExternalLink href={provider.key_url}>Google AI Studio</ExternalLink>; free-tier limits are set
              by Google.
            </>
          )}
        </p>
      </details>

      <button className="primary" type="submit" disabled={loading || missingQuery}>
        {loading ? (
          <>
            <Spinner /> Collecting…
          </>
        ) : (
          "Collect dataset"
        )}
      </button>
      {missingQuery && <small className="hint">Enter a {form.query?.label.toLowerCase()} first.</small>}
    </form>
  );
}
