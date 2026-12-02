import cytoscape from "cytoscape";
import { useEffect, useRef, useState } from "react";
import { api, type GEdge, type GNode } from "../api";
import { NODE_COLOR } from "../ui";

const idOf = (n: GNode) => String(n.id ?? n.barcode);
const label = (n: GNode) => String(n.name ?? n.title ?? n.id ?? n.barcode).replace(/\s*\(.*?\)\s*/g, " ").slice(0, 26);

interface Props { focus: string[]; highlight?: string[]; hidden?: string[]; onSelect: (n: GNode, edges: GEdge[]) => void; height?: number; limit?: number; refreshKey?: string; collapseLines?: boolean }

// Click-to-expand graph: each tap loads that node's bounded neighbourhood from the API (a real Cypher query). Pending proposals are dashed.
export default function GraphCanvas({ focus, highlight = [], hidden = [], onSelect, height = 420, limit = 24, refreshKey = "", collapseLines = false }: Props) {
  const box = useRef<HTMLDivElement>(null);
  const cy = useRef<cytoscape.Core | null>(null);
  const nodes = useRef(new Map<string, GNode>());
  const edges = useRef(new Map<string, GEdge>());
  const [status, setStatus] = useState("");
  const [shown, setShown] = useState({ n: 0, e: 0 });

  const merge = (n0: GNode[], e0: GEdge[], layout = true) => {
    const c = cy.current; if (!c) return;
    let n = n0, e = e0;
    if (collapseLines) {   // a recipe line is plumbing: show Recipe -requires-> Ingredient, with the quantity on the edge
      const lines = new Map(n0.filter((x) => x._labels[0] === "RecipeIngredient").map((x) => [idOf(x), x]));
      const recipeOf = new Map(e0.filter((x) => x.type === "REQUIRES").map((x) => [x.target, x.source]));
      const ingOf = new Map(e0.filter((x) => x.type === "REFERS_TO").map((x) => [x.source, x.target]));
      n = n0.filter((x) => x._labels[0] !== "RecipeIngredient");
      e = e0.filter((x) => x.type !== "REQUIRES" && x.type !== "REFERS_TO");
      for (const [lid, ln] of lines) { const r = recipeOf.get(lid), i = ingOf.get(lid); if (r && i) e.push({ type: "REQUIRES", source: r, target: i, props: { idx: String(ln.name ?? "") } }); }
    }
    const add: cytoscape.ElementDefinition[] = [];
    for (const node of n) {
      const id = idOf(node);
      if (hidden.includes(id) || c.getElementById(id).nonempty()) { nodes.current.set(id, node); continue; }
      nodes.current.set(id, node);
      add.push({ data: { id, label: label(node), kind: node._labels[0] ?? "Node", color: NODE_COLOR[node._labels[0]] ?? "#777", pending: node.status === "pending" || node.status === "pending_review" ? 1 : 0 } });
    }
    for (const ed of e) {
      const key = `${ed.source}|${ed.type}|${ed.target}|${ed.props.idx ?? ""}`;
      if (edges.current.has(key)) continue;
      if (!nodes.current.has(ed.source) && c.getElementById(ed.source).empty()) continue;
      if (!nodes.current.has(ed.target) && c.getElementById(ed.target).empty()) continue;
      edges.current.set(key, ed);
      const dashed = [ed.source, ed.target].some((x) => { const nn = nodes.current.get(x); return nn && (nn.status === "pending" || nn.status === "pending_review" || nn._labels[0] === "Contribution"); });
      add.push({ data: { id: key, source: ed.source, target: ed.target, label: (ed.type.toLowerCase().replace(/_/g, " ") + (collapseLines && ed.props.idx ? " " + String(ed.props.idx) : "")), dashed: dashed ? 1 : 0 } });
    }
    if (add.length) {
      c.add(add);
      if (layout) c.layout({ name: "cose", animate: false, nodeRepulsion: () => 9000, idealEdgeLength: () => 70, fit: true, padding: 24 }).run();
    }
    setShown({ n: c.nodes().length, e: c.edges().length });
  };

  const expand = async (id: string, layout = true) => {
    setStatus("Loading…");
    try { const g = await api.graph(id, limit); merge(g.nodes, g.edges, layout); setStatus(g.truncated ? "Only the first links are shown; click neighbours to continue." : ""); }
    catch (e) { setStatus((e as Error).message); }
  };

  useEffect(() => {
    if (!box.current) return;
    const c = cytoscape({
      container: box.current, minZoom: 0.3, maxZoom: 2.5, wheelSensitivity: 0.3,
      style: [
        { selector: "node", style: { "background-color": "data(color)", label: "data(label)", "font-size": 10, color: "#2b2118", "text-valign": "bottom", "text-margin-y": 3, width: 22, height: 22, "text-wrap": "wrap", "text-max-width": "90px", "border-width": 0 } },
        { selector: "node[pending = 1]", style: { "border-width": 3, "border-style": "dashed", "border-color": "#c23b22" } },
        { selector: "edge", style: { width: 1.5, "line-color": "#c9b99f", "target-arrow-color": "#c9b99f", "target-arrow-shape": "triangle", "curve-style": "bezier", label: "data(label)", "font-size": 8, color: "#5e5246", "text-rotation": "autorotate", "text-background-color": "#fffdf8", "text-background-opacity": 0.9 } },
        { selector: "edge[dashed = 1]", style: { "line-style": "dashed", "line-color": "#c23b22", "target-arrow-color": "#c23b22" } },
        { selector: ".hl", style: { "border-width": 4, "border-color": "#f3c34f", "z-index": 10 } },
        { selector: "edge.hl", style: { width: 3.5, "line-color": "#e07b00", "target-arrow-color": "#e07b00" } },
        { selector: "node:selected", style: { "border-width": 4, "border-color": "#1d5f8a" } },
      ],
    });
    cy.current = c;
    c.on("tap", "node", (ev) => {
      const id = ev.target.id();
      const n = nodes.current.get(id); if (!n) return;
      const around = [...edges.current.values()].filter((e) => e.source === id || e.target === id);
      onSelect(n, around);
      expand(id);
    });
    return () => { c.destroy(); cy.current = null; nodes.current.clear(); edges.current.clear(); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    const c = cy.current; if (!c) return;
    c.elements().remove(); nodes.current.clear(); edges.current.clear();
    (async () => { for (const [i, f] of focus.entries()) await expand(f, i === focus.length - 1); })();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [focus.join("|"), refreshKey]);

  useEffect(() => {
    const c = cy.current; if (!c) return;
    c.elements().removeClass("hl");
    highlight.forEach((id) => c.getElementById(id).addClass("hl"));
    c.edges().forEach((e) => { if (highlight.includes(e.source().id()) && highlight.includes(e.target().id())) e.addClass("hl"); });
  }, [highlight.join("|"), shown.n]);

  return (
    <div>
      <div ref={box} className="cy" style={{ height }} role="img" aria-label={`Knowledge graph with ${shown.n} nodes and ${shown.e} relationships. Use the node list below the graph for a text version.`} />
      <p className="muted small" aria-live="polite">{shown.n} nodes · {shown.e} relationships. Tap a node to open its details and load its neighbours. {status}</p>
      <details className="fold"><summary>Text version of the graph</summary>
        <ul className="small" style={{ margin: 0, paddingLeft: 18 }}>
          {[...edges.current.values()].slice(0, 80).map((e, i) => <li key={i}>{label(nodes.current.get(e.source) ?? { _labels: [], id: e.source })} —{e.type.toLowerCase().replace(/_/g, " ")}→ {label(nodes.current.get(e.target) ?? { _labels: [], id: e.target })}</li>)}
        </ul>
      </details>
    </div>
  );
}

export function Legend() {
  const items = ["Recipe", "Ingredient", "Product", "Substitution", "CulinaryContext", "Source", "PriceObservation", "Contribution", "Allergen"];
  return (
    <div className="legend" aria-label="Legend">
      {items.map((k) => <span key={k}><i style={{ background: NODE_COLOR[k] }} />{k}</span>)}
      <span><i style={{ background: "#fff", border: "2px dashed #c23b22" }} />pending (not used in recommendations)</span>
    </div>
  );
}
