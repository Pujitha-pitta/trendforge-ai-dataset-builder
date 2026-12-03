import type { Row } from "./types";

/** Chart colors: validated categorical palette slots, in fixed order, on a light surface. */
export const SERIES = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac"];

export const text = (value: unknown): string =>
  value === null || value === undefined ? "" : typeof value === "object" ? JSON.stringify(value) : String(value);

export const num = (value: unknown): number | null => {
  if (value === null || value === undefined || value === "") return null;
  const n = Number(value);
  return Number.isFinite(n) ? n : null;
};

export const fmtNum = (n: number, digits = 0) => n.toLocaleString(undefined, { maximumFractionDigits: digits });
export const signed = (n: number, digits = 0) => (n > 0 ? "+" : "") + fmtNum(n, digits);

export function fmtWhen(iso: string): string {
  const date = new Date(iso);
  return Number.isNaN(date.getTime()) ? iso : `${date.toISOString().slice(0, 16).replace("T", " ")} UTC`;
}

export function columnsOf(rows: Row[]): string[] {
  const seen = new Set<string>();
  for (const row of rows) for (const key of Object.keys(row)) seen.add(key);
  return [...seen];
}

export function dateSpan(rows: Row[]): string {
  if (rows.some((row) => "forecast_date" in row)) {
    const days = rows.map((row) => text(row.forecast_date)).filter((d) => /^\d{4}-\d{2}-\d{2}$/.test(d)).sort();
    if (!days.length) return "—";
    // Short form, e.g. "Dec 3 – Dec 9, 2026", so it fits in a metric card.
    const short = (d: string, year: boolean) =>
      new Date(`${d}T00:00:00Z`).toLocaleDateString("en-US", { month: "short", day: "numeric", year: year ? "numeric" : undefined, timeZone: "UTC" });
    const [first, last] = [days[0], days[days.length - 1]];
    return first === last ? short(first, true) : `${short(first, false)} – ${short(last, true)}`;
  }
  const years = rows.map((row) => text(row.created_at).slice(0, 4)).filter((y) => /^\d{4}$/.test(y)).sort();
  if (!years.length) return "—";
  const [first, last] = [years[0], years[years.length - 1]];
  return first === last ? first : `${first}–${last}`;
}

export function topCounts(rows: Row[], column: string, isList: boolean, limit = 10) {
  const counts = new Map<string, number>();
  for (const row of rows) {
    const raw = text(row[column]);
    const values = isList ? raw.split(";").map((v) => v.trim()) : [raw.trim()];
    for (const value of values) if (value) counts.set(value, (counts.get(value) ?? 0) + 1);
  }
  return [...counts]
    .sort((a, b) => b[1] - a[1])
    .slice(0, limit)
    .map(([name, value]) => ({ name, value }));
}

export function toCSV(rows: Row[]): string {
  const columns = columnsOf(rows);
  const escape = (value: unknown) => {
    const s = text(value);
    return /[",\r\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
  };
  // A byte-order mark lets Excel open the UTF-8 file with the right characters.
  return "﻿" + [columns.map(escape).join(","), ...rows.map((row) => columns.map((c) => escape(row[c])).join(","))].join("\r\n");
}

export function download(name: string, content: string, type: string) {
  const url = URL.createObjectURL(new Blob([content], { type }));
  const link = document.createElement("a");
  link.href = url;
  link.download = name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export const isLink = (value: unknown) => typeof value === "string" && /^https?:\/\//i.test(value);
