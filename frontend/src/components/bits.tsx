import { useEffect } from "react";
import type { QueryInfo, Source } from "../api";

export function QueryPanel({ queries }: { queries?: QueryInfo[] }) {
  if (!queries?.length) return null;
  const rows = queries.reduce((a, q) => a + q.rows, 0);
  const ms = queries.reduce((a, q) => a + q.ms, 0);
  return (
    <details className="fold">
      <summary>How Relate answered this · {queries.length} {queries.length === 1 ? "query" : "queries"}, {rows} rows, {ms.toFixed(1)} ms</summary>
      <p className="muted small">The real Cypher that ran against the Relate graph for this answer, with its parameters. Calculations (units, nutrition, cost) happen afterwards in Python.</p>
      {queries.map((q, i) => (
        <div key={i}>
          <b className="small">{q.purpose}</b> <span className="muted small">· ran {q.count}× · {q.rows} rows · {q.ms} ms</span>
          <pre className="cypher">{q.cypher}</pre>
          {Object.keys(q.params).length > 0 && (
            <div className="muted small">parameters: {Object.entries(q.params).map(([k, v]) => "$" + k + " = " + JSON.stringify(v)).join(" · ")}</div>
          )}
        </div>
      ))}
    </details>
  );
}

export function Sources({ sources }: { sources: Source[] }) {
  if (!sources.length) return <span className="tag warn">no source recorded</span>;
  return (
    <ul className="small" style={{ margin: "4px 0", paddingLeft: 18 }}>
      {sources.map((s) => (
        <li key={s.id}>
          {s.url ? <a href={s.url} target="_blank" rel="noreferrer noopener">{s.title ?? s.id}</a> : (s.title ?? s.id)}
          {s.publisher ? <span className="muted"> · {s.publisher}</span> : null}
        </li>
      ))}
    </ul>
  );
}

export function Toast({ text, onDone }: { text: string; onDone: () => void }) {
  useEffect(() => { const t = setTimeout(onDone, 4500); return () => clearTimeout(t); }, [text, onDone]);
  return <div className="toast" role="status">{text}</div>;
}

export function Coverage({ have, total, label }: { have: number; total: number; label: string }) {
  const full = have === total;
  return <span className={"tag " + (full ? "ok" : "warn")}>{full ? `all ${total} ${label}` : `${have} of ${total} ${label}`}</span>;
}
