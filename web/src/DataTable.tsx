import { useMemo, useState } from "react";
import { columnsOf, isLink, num, text } from "./format";
import type { Row } from "./types";

const PAGE = 50;

export default function DataTable({ rows }: { rows: Row[] }) {
  const columns = useMemo(() => columnsOf(rows), [rows]);
  const [sortBy, setSortBy] = useState<string | null>(null);
  const [descending, setDescending] = useState(true);
  const [page, setPage] = useState(0);

  const sorted = useMemo(() => {
    if (!sortBy) return rows;
    const numeric = rows.every((r) => r[sortBy] == null || r[sortBy] === "" || num(r[sortBy]) !== null);
    const key = (r: Row) => (numeric ? num(r[sortBy]) ?? -Infinity : text(r[sortBy]).toLowerCase());
    return [...rows].sort((a, b) => {
      const [x, y] = [key(a), key(b)];
      const order = x < y ? -1 : x > y ? 1 : 0;
      return descending ? -order : order;
    });
  }, [rows, sortBy, descending]);

  const pages = Math.max(1, Math.ceil(sorted.length / PAGE));
  const current = Math.min(page, pages - 1);
  const visible = sorted.slice(current * PAGE, current * PAGE + PAGE);

  function toggle(column: string) {
    if (sortBy === column) setDescending(!descending);
    else {
      setSortBy(column);
      setDescending(true);
    }
    setPage(0);
  }

  if (!rows.length) return <p className="muted">No records match the current filter.</p>;

  return (
    <>
      <div className="table-wrap">
        <table>
          <thead>
            <tr>
              {columns.map((c) => (
                <th key={c} aria-sort={sortBy === c ? (descending ? "descending" : "ascending") : undefined}>
                  <button type="button" onClick={() => toggle(c)}>
                    {c}
                    <span className="sort-mark">{sortBy === c ? (descending ? "↓" : "↑") : ""}</span>
                  </button>
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {visible.map((row, i) => (
              <tr key={`${text(row.id)}-${i}`}>
                {columns.map((c) => {
                  const value = row[c];
                  const shown = text(value);
                  return (
                    <td key={c} title={shown.length > 40 ? shown : undefined} className={num(value) !== null ? "num" : undefined}>
                      {isLink(value) ? (
                        <a href={shown} target="_blank" rel="noopener noreferrer">
                          {shown.replace(/^https?:\/\/(www\.)?/, "")}
                        </a>
                      ) : (
                        shown
                      )}
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {pages > 1 && (
        <div className="pager">
          <button type="button" disabled={current === 0} onClick={() => setPage(current - 1)}>
            ← Previous
          </button>
          <span>
            Rows {current * PAGE + 1}–{Math.min(sorted.length, (current + 1) * PAGE)} of {sorted.length}
          </span>
          <button type="button" disabled={current >= pages - 1} onClick={() => setPage(current + 1)}>
            Next →
          </button>
        </div>
      )}
    </>
  );
}
