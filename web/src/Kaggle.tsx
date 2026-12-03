import { useEffect, useState, type FormEvent } from "react";
import { ApiError, packageExists, prepareKaggle } from "./api";
import type { CollectResult, KagglePackage } from "./types";
import { Alert } from "./ui";

function suggestedSlug(result: CollectResult) {
  if (result.slug === "hacker_news") return `hacker-news-${result.label.split(" · ")[1] ?? "snapshot"}-snapshot`;
  if (result.slug === "project_topic") return "project-topic-snapshot";
  return `${result.slug.replace(/_/g, "-")}-snapshot`;
}

export default function Kaggle({ result }: { result: CollectResult }) {
  const [username, setUsername] = useState("");
  const [slug, setSlug] = useState(() => suggestedSlug(result));
  const [existing, setExisting] = useState<string | null>(null);
  const [overwrite, setOverwrite] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [done, setDone] = useState<KagglePackage | null>(null);
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    if (!slug.trim()) return setExisting(null);
    let live = true;
    const timer = setTimeout(() => {
      packageExists(slug).then(
        (r) => live && setExisting(r.exists ? r.path : null),
        () => live && setExisting(null),
      );
    }, 250);
    return () => {
      live = false;
      clearTimeout(timer);
    };
  }, [slug, done]);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setError("");
    setDone(null);
    if (!username.trim() || !slug.trim()) return setError("Enter your Kaggle username and a dataset slug first.");
    setBusy(true);
    try {
      const pkg = await prepareKaggle({
        snapshot_id: result.snapshot_id,
        rows: result.snapshot_id === null ? result.rows : null,
        username: username.trim(),
        slug: slug.trim(),
        source_label: result.label,
        overwrite,
      });
      setDone(pkg);
      setOverwrite(false);
    } catch (e) {
      setError(
        e instanceof ApiError && e.status === 409
          ? "That package folder already exists. Tick “Replace it” to overwrite, or choose a new slug."
          : e instanceof Error
            ? e.message
            : String(e),
      );
    } finally {
      setBusy(false);
    }
  }

  async function copy() {
    if (!done) return;
    await navigator.clipboard.writeText(done.command);
    setCopied(true);
    setTimeout(() => setCopied(false), 1500);
  }

  return (
    <section className="kaggle">
      <h2>Prepare for Kaggle</h2>
      <p className="caption">
        The package always includes all {result.rows.length} collected records, with column descriptions for Kaggle. It's written to
        this computer only; nothing is uploaded.
      </p>
      <form className="kaggle-form" onSubmit={submit}>
        <label className="field">
          <span>Your Kaggle username</span>
          <input value={username} onChange={(e) => setUsername(e.target.value)} placeholder="your-kaggle-username" autoComplete="off" />
        </label>
        <label className="field">
          <span>Dataset slug</span>
          <input value={slug} onChange={(e) => setSlug(e.target.value)} spellCheck={false} />
        </label>
        <button type="submit" className="secondary" disabled={busy}>
          {busy ? "Preparing…" : "Prepare Kaggle package"}
        </button>
      </form>
      {existing && !done && (
        <label className="check">
          <input type="checkbox" checked={overwrite} onChange={(e) => setOverwrite(e.target.checked)} />
          <span>
            A package already exists at <code>{existing}</code>. Replace it.
          </span>
        </label>
      )}
      {error && <Alert tone="warn">{error}</Alert>}
      {done && (
        <>
          <Alert tone="ok">
            Package prepared at <code>{done.path}</code> ({done.records} records). Nothing has been uploaded.
          </Alert>
          <div className="command">
            <code>{done.command}</code>
            <button type="button" onClick={copy}>
              {copied ? "Copied" : "Copy"}
            </button>
          </div>
          <p className="caption">
            The Kaggle CLI creates the dataset as private by default. Review the files and source attribution before uploading. Add{" "}
            <code>--public</code> only if you deliberately want public distribution.
          </p>
        </>
      )}
    </section>
  );
}
