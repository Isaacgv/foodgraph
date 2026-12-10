import { useState } from "react";
import type { GEdge, GNode } from "../api";
import type { Nav } from "../App";
import ConnectPanel from "../components/ConnectPanel";
import CypherConsole from "../components/CypherConsole";
import SourceImpactPanel from "../components/SourceImpactPanel";
import GraphCanvas, { Legend } from "../components/GraphCanvas";

const STARTS = [
  { id: "rec_pancakes", label: "Pancakes" }, { id: "ing_egg", label: "Egg" }, { id: "ing_butter", label: "Butter" },
  { id: "sub_egg_flax", label: "Egg → flax substitution" }, { id: "ing_flour_wheat", label: "Wheat flour" },
];

export default function GraphExplorer({ nav, initial }: { nav: Nav; initial?: string }) {
  const [focus, setFocus] = useState(initial ?? "rec_pancakes");
  const [sel, setSel] = useState<{ n: GNode; e: GEdge[] } | null>(null);
  return (
    <div className="grid">
      <section className="card">
        <h2>How everything connects</h2>
        <p className="muted small">You never need this to cook, but it shows where the answers come from. Tap any circle to see what it is linked to. Dashed red means a suggestion that is still waiting for review.</p>
        <div className="row">{STARTS.map((s) => <button key={s.id} className={"chip" + (focus === s.id ? " on" : "")} onClick={() => { setFocus(s.id); setSel(null); }}>{s.label}</button>)}</div>
        <Legend />
        <GraphCanvas focus={[focus]} highlight={[focus]} height={460} onSelect={(n, e) => setSel({ n, e })} />
      </section>
      {sel && <NodeDrawer sel={sel} close={() => setSel(null)} nav={nav} />}
      <ConnectPanel />
      <SourceImpactPanel />
      <CypherConsole />
    </div>
  );
}

function NodeDrawer({ sel, close, nav }: { sel: { n: GNode; e: GEdge[] }; close: () => void; nav: Nav }) {
  const n = sel.n;
  const hide = new Set(["_labels", "values", "texts"]);
  const rows = Object.entries(n).filter(([k, v]) => !hide.has(k) && v !== null && v !== "" && typeof v !== "object");
  const kind = n._labels[0];
  return (
    <aside className="drawer" aria-label="Node details">
      <div className="row spread"><h3>{String(n.name ?? n.id)}</h3><button className="btn alt small" onClick={close}>Close</button></div>
      <span className="tag">{kind}</span>
      {n.status === "pending" || n.status === "pending_review" ? <span className="tag warn" style={{ marginLeft: 6 }}>{String(n.status)}</span> : null}
      <dl className="small">
        {rows.slice(0, 14).map(([k, v]) => (
          <div key={k}><dt style={{ display: "inline", fontWeight: 700 }}>{k.replace(/_/g, " ")}: </dt>
            <dd style={{ display: "inline", margin: 0 }}>{k === "url" && String(v).startsWith("https://") ? <a href={String(v)} target="_blank" rel="noreferrer noopener">{String(v)}</a> : String(v)}</dd></div>
        ))}
      </dl>
      <h4>Relationships loaded</h4>
      <ul className="small">{sel.e.slice(0, 14).map((e, i) => <li key={i}>{e.source === n.id || e.source === n.barcode ? "→" : "←"} {e.type.toLowerCase().replace(/_/g, " ")} {e.source === n.id ? e.target : e.source}{e.props?.ml_per_unit ? ` (${String(e.props.ml_per_unit)} ml per unit)` : ""}{e.props?.volume_ratio ? ` (×${String(e.props.volume_ratio)} by volume)` : ""}</li>)}</ul>
      <div className="row">
        {kind === "Recipe" && <button className="btn small" onClick={() => nav.go("recipe", String(n.id))}>Open recipe</button>}
        {kind === "Product" && <button className="btn small" onClick={() => nav.go("products", String(n.barcode))}>Open product</button>}
      </div>
    </aside>
  );
}
