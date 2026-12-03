import { useEffect, useState } from "react";
import { collect, getConfig } from "./api";
import BuildForm from "./BuildForm";
import Results from "./Results";
import type { CollectRequest, CollectResult, Config } from "./types";
import { Alert, Spinner } from "./ui";

const message = (error: unknown) => (error instanceof Error ? error.message : String(error));

export default function App() {
  const [config, setConfig] = useState<Config | null>(null);
  const [configError, setConfigError] = useState("");
  const [result, setResult] = useState<CollectResult | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    getConfig().then(setConfig, (e) => setConfigError(message(e)));
  }, []);

  async function run(body: CollectRequest) {
    setLoading(true);
    setError("");
    try {
      setResult(await collect(body));
    } catch (e) {
      setError(message(e));
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="shell">
      <aside className="sidebar" aria-label="Build a dataset">
        <div className="brand">
          <span className="brand-mark" aria-hidden="true" />
          TrendForge
        </div>
        {config ? (
          <BuildForm config={config} loading={loading} onSubmit={run} />
        ) : configError ? (
          <Alert tone="error">{configError}</Alert>
        ) : (
          <p className="muted">
            <Spinner /> Loading sources…
          </p>
        )}
      </aside>

      <main className="main">
        <header className={result ? "hero hero-compact" : "hero"}>
          <div className="eyebrow">Open data pipeline · Python + AI</div>
          <h1>
            Signal in <em>the stream.</em>
          </h1>
          {!result && (
            <p className="intro">
              Search across eight public sources for a project topic, or build a weather dataset by location. Add optional AI
              labels, explore the results with charts, track how they change, and prepare a tidy Kaggle package.
            </p>
          )}
        </header>

        {error && <Alert tone="error">{error}</Alert>}
        {loading && (
          <div className="loading" role="status">
            <Spinner /> Collecting records and preparing your dataset…
          </div>
        )}
        {result ? (
          <Results key={result.generated_at + result.label} result={result} hosted={config?.hosted ?? false} />
        ) : (
          !loading && (
            <section className="empty">
              <p>
                Choose a source and press <strong>Collect dataset</strong> to build your first snapshot.
              </p>
              <ul className="features">
                <li>Ten public APIs, no account needed</li>
                <li>Cleaning and de-duplication</li>
                <li>Optional AI topic labels (Gemini free tier)</li>
                <li>Charts and trend tracking</li>
                <li>CSV / JSON export</li>
                <li>Kaggle dataset packaging</li>
              </ul>
            </section>
          )
        )}
      </main>
    </div>
  );
}
