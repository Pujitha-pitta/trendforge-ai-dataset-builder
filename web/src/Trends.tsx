import { useEffect, useMemo, useState } from "react";
import { CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { getTrends } from "./api";
import { AXIS, GRID, TOOLTIP } from "./Charts";
import { SERIES, fmtNum, fmtWhen, signed } from "./format";
import type { Brief, Trends as TrendsData } from "./types";
import { Alert, Card, ExternalLink, Metric, Spinner } from "./ui";

function BriefList({ items }: { items: Brief[] }) {
  if (!items.length) return <p className="muted">None.</p>;
  return (
    <ul className="brief-list">
      {items.slice(0, 50).map((item) => (
        <li key={item.id}>{item.url ? <ExternalLink href={item.url}>{item.title || item.id}</ExternalLink> : item.title || item.id}</li>
      ))}
      {items.length > 50 && <li className="muted">…and {items.length - 50} more</li>}
    </ul>
  );
}

export default function Trends({ snapshotId }: { snapshotId: number | null }) {
  const [olderId, setOlderId] = useState<number | null>(null);
  const [data, setData] = useState<TrendsData | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    if (snapshotId === null) return;
    let live = true;
    setError("");
    getTrends(snapshotId, olderId).then(
      (d) => live && setData(d),
      (e) => live && setError(e instanceof Error ? e.message : String(e)),
    );
    return () => {
      live = false;
    };
  }, [snapshotId, olderId]);

  const chart = useMemo(() => {
    if (!data?.series) return null;
    const byTime = new Map<string, Record<string, number | string>>();
    for (const p of data.series.points) {
      const point = byTime.get(p.collected_at) ?? { at: p.collected_at };
      point[p.id] = p.change;
      byTime.set(p.collected_at, point);
    }
    return [...byTime.values()].sort((a, b) => String(a.at).localeCompare(String(b.at)));
  }, [data]);

  if (snapshotId === null)
    return (
      <Alert>
        History saving was off for this run. Tick <strong>Save to history</strong> and collect again to start tracking this search.
      </Alert>
    );
  if (error) return <Alert tone="error">{error}</Alert>;
  if (!data)
    return (
      <p className="muted">
        <Spinner /> Loading history…
      </p>
    );
  if (!data.earlier.length)
    return (
      <Alert>
        This is the first saved snapshot of this search. Collect the same search again later (tick <strong>Fetch fresh data</strong>)
        to see which records are new, which dropped out, and how scores moved. For automatic daily snapshots, see{" "}
        <em>Track a search on a schedule</em> in the README.
      </Alert>
    );

  const diff = data.diff!;
  const name = diff.metric_name ?? "Value";
  const stamp = (iso: unknown) => fmtWhen(String(iso)).replace(" UTC", "");

  return (
    <div className="trends">
      <label className="field inline">
        <span>Compare with</span>
        <select value={data.older_id ?? ""} onChange={(e) => setOlderId(Number(e.target.value))}>
          {data.earlier.map((s) => (
            <option key={s.id} value={s.id}>
              {fmtWhen(s.collected_at)} · {s.record_count} records
            </option>
          ))}
        </select>
      </label>

      <div className="metrics">
        <Metric label="New records" value={diff.new.length} />
        <Metric label="Dropped out" value={diff.dropped.length} />
        <Metric label={`${name} up`} value={diff.up} />
        <Metric label={`${name} down`} value={diff.down} />
      </div>

      {diff.changes.length > 0 ? (
        <Card title={`Biggest ${name.toLowerCase()} changes`} wide>
          <div className="table-wrap short">
            <table>
              <thead>
                <tr>
                  <th>Title</th>
                  <th className="num">Before</th>
                  <th className="num">Now</th>
                  <th className="num">Change</th>
                  <th className="num">Change %</th>
                </tr>
              </thead>
              <tbody>
                {diff.changes.map((c) => (
                  <tr key={c.id}>
                    <td title={c.title}>{c.title}</td>
                    <td className="num">{fmtNum(c.before)}</td>
                    <td className="num">{fmtNum(c.after)}</td>
                    <td className={`num ${c.change > 0 ? "up" : "down"}`}>{signed(c.change)}</td>
                    <td className="num">{c.change_pct === null ? "—" : `${c.change_pct > 0 ? "+" : ""}${c.change_pct.toFixed(2)}%`}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      ) : (
        diff.metric && <p className="muted">No {name.toLowerCase()} changes between these snapshots.</p>
      )}

      <div className="chart-grid">
        <Card title={`New since then (${diff.new.length})`}>
          <BriefList items={diff.new} />
        </Card>
        <Card title={`No longer in results (${diff.dropped.length})`}>
          <BriefList items={diff.dropped} />
        </Card>
      </div>

      {chart && data.series && (
        <Card title={`${name} gained since first snapshot · top ${data.series.records.length} records`} wide>
          <ResponsiveContainer width="100%" height={340}>
            <LineChart data={chart} margin={{ left: 0, right: 24, top: 8, bottom: 4 }}>
              <CartesianGrid vertical={false} stroke={GRID} />
              <XAxis dataKey="at" tickFormatter={stamp} {...AXIS} />
              <YAxis tickFormatter={(v) => signed(Number(v))} width={64} {...AXIS} />
              <Tooltip {...TOOLTIP} labelFormatter={(v) => fmtWhen(String(v))} formatter={(v, n) => [signed(Number(v)), n]} />
              <Legend verticalAlign="bottom" align="left" iconType="plainline" wrapperStyle={{ paddingTop: 12 }} />
              {data.series.records.map((r, i) => (
                <Line
                  key={r.id}
                  dataKey={r.id}
                  name={r.name}
                  stroke={SERIES[i % SERIES.length]}
                  strokeWidth={2}
                  dot={{ r: 3.5, fill: SERIES[i % SERIES.length] }}
                  connectNulls
                />
              ))}
            </LineChart>
          </ResponsiveContainer>
        </Card>
      )}

      <details className="snapshots">
        <summary>All saved snapshots of this search ({data.snapshots.length})</summary>
        <ul>
          {data.snapshots.map((s) => (
            <li key={s.id}>
              <span className="mono">#{s.id}</span> {fmtWhen(s.collected_at)} · {s.record_count} records
              {s.id === snapshotId && <span className="pill pill-on">this run</span>}
            </li>
          ))}
        </ul>
      </details>
    </div>
  );
}
