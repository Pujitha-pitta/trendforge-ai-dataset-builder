import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { SERIES, fmtNum, num, text, topCounts } from "./format";
import { BREAKDOWNS, SCORE_LABELS } from "./sources";
import type { Row } from "./types";
import { Card } from "./ui";

export const GRID = "#e4e6dc";
export const AXIS = { stroke: "#9aa197", fontSize: 12, tickLine: false } as const;
export const TOOLTIP = {
  contentStyle: { borderRadius: 10, border: "1px solid #dfe2d6", boxShadow: "0 6px 20px rgba(25,37,31,.08)", fontSize: 13 },
  cursor: { fill: "rgba(25,37,31,0.05)" },
};

const clip = (s: string, n = 30) => (s.length > n ? `${s.slice(0, n - 1)}…` : s);

function HBar({ data, valueLabel }: { data: { name: string; value: number }[]; valueLabel: string }) {
  // Size the label column to the longest (clipped) label, so short labels don't waste space and long ones aren't cut.
  const labelWidth = Math.min(210, 16 + 6.6 * Math.max(...data.map((d) => clip(d.name).length)));
  return (
    <ResponsiveContainer width="100%" height={Math.max(150, 32 * data.length + 36)}>
      <BarChart data={data} layout="vertical" margin={{ left: 4, right: 20, top: 4, bottom: 4 }}>
        <CartesianGrid horizontal={false} stroke={GRID} />
        <XAxis type="number" allowDecimals={false} tickFormatter={(v) => fmtNum(Number(v))} {...AXIS} />
        <YAxis type="category" dataKey="name" width={labelWidth} interval={0} tickFormatter={(v) => clip(String(v))} {...AXIS} stroke="#4a554d" />
        <Tooltip {...TOOLTIP} formatter={(v) => [fmtNum(Number(v)), valueLabel]} />
        <Bar dataKey="value" fill={SERIES[0]} radius={[0, 4, 4, 0]} barSize={18} />
      </BarChart>
    </ResponsiveContainer>
  );
}

function Weather({ rows }: { rows: Row[] }) {
  const data = [...rows]
    .sort((a, b) => text(a.forecast_date).localeCompare(text(b.forecast_date)))
    .map((r) => ({
      date: text(r.forecast_date),
      Max: num(r.temperature_max_c),
      Min: num(r.temperature_min_c),
      rain: num(r.precipitation_mm),
    }));
  const day = (v: unknown) => new Date(`${v}T00:00:00Z`).toLocaleDateString(undefined, { month: "short", day: "numeric", timeZone: "UTC" });
  return (
    <div className="chart-grid">
      <Card title="Daily temperature range" wide>
        <ResponsiveContainer width="100%" height={300}>
          <LineChart data={data} margin={{ left: 0, right: 20, top: 8, bottom: 4 }}>
            <CartesianGrid vertical={false} stroke={GRID} />
            <XAxis dataKey="date" tickFormatter={day} {...AXIS} />
            <YAxis unit="°" {...AXIS} />
            <Tooltip {...TOOLTIP} labelFormatter={day} formatter={(v, name) => [`${fmtNum(Number(v), 1)} °C`, name]} />
            <Legend verticalAlign="top" height={30} iconType="plainline" />
            <Line dataKey="Max" stroke={SERIES[1]} strokeWidth={2} dot={{ r: 3.5, fill: SERIES[1] }} />
            <Line dataKey="Min" stroke={SERIES[0]} strokeWidth={2} dot={{ r: 3.5, fill: SERIES[0] }} />
          </LineChart>
        </ResponsiveContainer>
      </Card>
      <Card title="Daily precipitation" wide>
        <ResponsiveContainer width="100%" height={240}>
          <BarChart data={data} margin={{ left: 0, right: 20, top: 8, bottom: 4 }}>
            <CartesianGrid vertical={false} stroke={GRID} />
            <XAxis dataKey="date" tickFormatter={day} {...AXIS} />
            <YAxis unit=" mm" width={60} {...AXIS} />
            <Tooltip {...TOOLTIP} labelFormatter={day} formatter={(v) => [`${fmtNum(Number(v), 1)} mm`, "Precipitation"]} />
            <Bar dataKey="rain" fill={SERIES[0]} radius={[4, 4, 0, 0]} maxBarSize={40} />
          </BarChart>
        </ResponsiveContainer>
      </Card>
    </div>
  );
}

export default function Charts({ rows, slug }: { rows: Row[]; slug: string }) {
  if (!rows.length) return <p className="muted">No records match the current filter.</p>;
  if (slug === "open_meteo") return <Weather rows={rows} />;

  const cards = [];

  const scoreLabel = SCORE_LABELS[slug];
  if (scoreLabel) {
    const top = rows
      .map((r) => ({ name: text(r.title), value: num(r.score) }))
      .filter((r): r is { name: string; value: number } => r.value !== null)
      .sort((a, b) => b.value - a.value)
      .slice(0, 10);
    if (top.length)
      cards.push(
        <Card key="score" title={`Top 10 by ${scoreLabel.toLowerCase()}`}>
          <HBar data={top} valueLabel={scoreLabel} />
        </Card>,
      );
  }

  const breakdown = BREAKDOWNS[slug];
  if (breakdown) {
    const counts = topCounts(rows, breakdown.column, breakdown.list);
    if (counts.length > 1)
      cards.push(
        <Card key="breakdown" title={breakdown.title}>
          <HBar data={counts} valueLabel="Records" />
        </Card>,
      );
  }

  const topics = topCounts(rows, "ai_topic", false);
  if (topics.length)
    cards.push(
      <Card key="ai" title="AI topic labels">
        <HBar data={topics} valueLabel="Records" />
      </Card>,
    );

  const years = new Map<string, number>();
  for (const r of rows) {
    const year = text(r.created_at).slice(0, 4);
    if (/^\d{4}$/.test(year)) years.set(year, (years.get(year) ?? 0) + 1);
  }
  if (years.size > 1) {
    const perYear = [...years].sort().map(([year, records]) => ({ year, records }));
    cards.push(
      <Card key="years" title="Records by year" wide>
        <ResponsiveContainer width="100%" height={240}>
          <BarChart data={perYear} margin={{ left: 0, right: 20, top: 8, bottom: 4 }}>
            <CartesianGrid vertical={false} stroke={GRID} />
            <XAxis dataKey="year" {...AXIS} />
            <YAxis allowDecimals={false} {...AXIS} />
            <Tooltip {...TOOLTIP} formatter={(v) => [fmtNum(Number(v)), "Records"]} />
            <Bar dataKey="records" fill={SERIES[0]} radius={[4, 4, 0, 0]} maxBarSize={48} />
          </BarChart>
        </ResponsiveContainer>
      </Card>,
    );
  }

  if (!cards.length)
    return <p className="muted">There isn't enough variety in this dataset for a useful chart. Try more records or another source.</p>;
  return <div className="chart-grid">{cards}</div>;
}
