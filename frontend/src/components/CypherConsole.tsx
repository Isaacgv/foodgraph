import cytoscape from "cytoscape";
import { useEffect, useRef, useState } from "react";
import { api, type CyEdge, type CyNode, type CypherExample, type CypherResult } from "../api";
import { NODE_COLOR } from "../ui";

const START = "MATCH (r:Recipe)-[:IN_CONTEXT]->(c:CulinaryContext)\nRETURN r, c\nLIMIT 25";

const caption = (n: CyNode) => String(n.props.name ?? n.props.title ?? n.props.id ?? n.props.barcode ?? n.labels[0] ?? n.key).replace(/\s*\(.*?\)\s*/g, " ").slice(0, 28);
const short = (s: string, n = 140) => (s.length > n ? s.slice(0, n) + "…" : s);

function Cell({ v }: { v: unknown }) {
  if (v === null || v === undefined) return <span className="muted">null</span>;
  if (typeof v === "object" && v !== null) {
    const o = v as Record<string, unknown>;
    if ("_node" in o) {
      const n = { key: String(o._node), labels: o.labels as string[], props: o.props as Record<string, unknown> };
      return <span className="cy-node" style={{ borderColor: NODE_COLOR[n.labels[0]] ?? "#777" }}>(:{n.labels.join(":")} {caption(n)})</span>;
    }
    if ("_rel" in o) return <span className="cy-rel">[:{String(o.type)}]</span>;
    if ("_path" in o) return <span className="cy-rel">path of {(o._path as unknown[]).length} nodes</span>;
    return <code>{short(JSON.stringify(v))}</code>;
  }
  return <>{short(String(v))}</>;
}

export function ResultGraph({ nodes, edges, height = 380, label }: { nodes: CyNode[]; edges: CyEdge[]; height?: number; label?: string }) {
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!box.current) return;
    const c = cytoscape({
      container: box.current, minZoom: 0.3, maxZoom: 2.5, wheelSensitivity: 0.3,
      elements: [
        ...nodes.map((n) => ({ data: { id: "n" + n.key, label: caption(n), color: NODE_COLOR[n.labels[0]] ?? "#777" } })),
        ...edges.map((e) => ({ data: { id: "e" + e.key, source: "n" + e.source, target: "n" + e.target, label: e.type.toLowerCase().replace(/_/g, " ") } })),
      ],
      style: [
        { selector: "node", style: { "background-color": "data(color)", label: "data(label)", "font-size": 10, color: "#2b2118", "text-valign": "bottom", "text-margin-y": 3, width: 22, height: 22, "text-wrap": "wrap", "text-max-width": "90px" } },
        { selector: "edge", style: { width: 1.5, "line-color": "#c9b99f", "target-arrow-color": "#c9b99f", "target-arrow-shape": "triangle", "curve-style": "bezier", label: "data(label)", "font-size": 8, color: "#5e5246", "text-rotation": "autorotate", "text-background-color": "#fffdf8", "text-background-opacity": 0.9 } },
      ],
    });
    const w = box.current.clientWidth, h = box.current.clientHeight;          // spread over the whole box, like the graph above (same layout)
    c.layout({ name: "cose", animate: false, nodeRepulsion: () => 9000, idealEdgeLength: () => 70, fit: true, padding: 24, boundingBox: { x1: 0, y1: 0, w, h } } as cytoscape.LayoutOptions).run();
    return () => c.destroy();
  }, [nodes, edges]);
  return <div ref={box} className="cy" style={{ height }} role="img" aria-label={label ?? `Graph of the result: ${nodes.length} nodes and ${edges.length} relationships`} />;
}

// Your own Cypher against the Relate graph. Read-only: write clauses are refused, a sandbox runs it in a transaction that is always
// rolled back, and Relate's statement timeout stops slow queries.
export default function CypherConsole() {
  const [examples, setExamples] = useState<CypherExample[]>([]);
  const [query, setQuery] = useState(START);
  const [params, setParams] = useState("{}");
  const [res, setRes] = useState<CypherResult | null>(null);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const [tab, setTab] = useState<"table" | "graph">("table");

  useEffect(() => { api.cypherExamples().then((r) => setExamples(r.examples)).catch(() => undefined); }, []);

  const run = async (q = query, p = params) => {
    let parsed: Record<string, unknown>;
    try { parsed = JSON.parse(p || "{}"); } catch { setErr("Parameters must be a JSON object, for example {\"ing\": \"ing_egg\"}"); return; }
    setBusy(true); setErr("");
    try {
      const r = await api.cypher(q, parsed);
      setRes(r); setTab(r.graph.nodes.length ? "graph" : "table");
    } catch (e) { setRes(null); setErr((e as Error).message); } finally { setBusy(false); }
  };
  const pick = (i: number) => {
    const ex = examples[i]; if (!ex) return;
    const q = ex.query.replace(/ (MATCH|OPTIONAL MATCH|WHERE|WITH|RETURN|ORDER BY|UNWIND|LIMIT) /g, "\n$1 ");
    const p = JSON.stringify(ex.params, null, 1);
    setQuery(q); setParams(p); run(q, p);
  };

  return (
    <section className="card" aria-labelledby="cy-title">
      <h2 id="cy-title">Ask the graph in Cypher</h2>
      <p className="muted small">Write your own query against the same Relate graph the app uses. It is read-only: anything that would change the graph is refused, and it stops after 2 seconds and shows at most 200 rows. Suggestions you made in this sandbox are included.</p>
      <label className="small" htmlFor="cy-example"><b>Start from an example</b></label>
      <select id="cy-example" defaultValue="" onChange={(e) => pick(Number(e.target.value))} style={{ width: "100%" }}>
        <option value="" disabled>Choose one of {examples.length} ready-made queries…</option>
        {examples.map((ex, i) => <option key={i} value={i}>{ex.title}</option>)}
      </select>
      <label className="small" htmlFor="cy-query"><b>Cypher</b> <span className="muted">(Ctrl+Enter runs it)</span></label>
      <textarea id="cy-query" className="cypher-input" rows={6} spellCheck={false} value={query} onChange={(e) => setQuery(e.target.value)}
        onKeyDown={(e) => { if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) { e.preventDefault(); run(); } }} />
      <details className="fold">
        <summary>Parameters (JSON){params.trim() !== "{}" ? " · " + short(params.replace(/\s+/g, " "), 60) : ""}</summary>
        <label className="small sr-only" htmlFor="cy-params">Parameters as JSON</label>
        <textarea id="cy-params" className="cypher-input" rows={3} spellCheck={false} value={params} onChange={(e) => setParams(e.target.value)} />
      </details>
      <div className="row">
        <button className="btn" onClick={() => run()} disabled={busy}>{busy ? "Running…" : "Run query"}</button>
        {res && <span className="muted small" role="status">{res.rows.length}{res.truncated ? "+" : ""} rows · {res.ms} ms · on {res.graph_of}{res.truncated ? ` · first ${res.limits.max_rows} shown` : ""}</span>}
      </div>
      {err && <div className="err" role="alert">{err}</div>}
      {res && (
        <>
          {res.graph.nodes.length > 0 && (
            <div className="row" role="tablist" aria-label="Result view">
              <button role="tab" aria-selected={tab === "graph"} className={"chip" + (tab === "graph" ? " on" : "")} onClick={() => setTab("graph")}>Graph · {res.graph.nodes.length} nodes, {res.graph.edges.length} relationships</button>
              <button role="tab" aria-selected={tab === "table"} className={"chip" + (tab === "table" ? " on" : "")} onClick={() => setTab("table")}>Table</button>
            </div>
          )}
          {tab === "graph" && res.graph.nodes.length > 0 ? <ResultGraph nodes={res.graph.nodes} edges={res.graph.edges} /> : (
            <div className="cy-table-wrap">
              <table className="cy-table">
                <thead><tr>{res.columns.map((c) => <th key={c} scope="col">{c}</th>)}</tr></thead>
                <tbody>{res.rows.map((r, i) => <tr key={i}>{res.columns.map((c) => <td key={c}><Cell v={r[c]} /></td>)}</tr>)}</tbody>
              </table>
              {!res.rows.length && <p className="muted small">No rows.</p>}
            </div>
          )}
        </>
      )}
    </section>
  );
}
