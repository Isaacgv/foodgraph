import { useEffect, useState } from "react";
import { api, type Connection } from "../api";
import { NODE_COLOR } from "../ui";
import { QueryPanel } from "./bits";
import { ResultGraph } from "./CypherConsole";

type Option = { id: string; name: string };

const PAIRS = [
  { a: "rec_pancakes", b: "allergen_milk", label: "Why are pancakes not milk-free?" },
  { a: "ing_banana", b: "rec_pancakes", label: "Banana and pancakes" },
  { a: "ing_flaxseed", b: "rec_banana_bread", label: "Flaxseed and banana bread" },
  { a: "rec_pancakes", b: "rec_tomato_soup", label: "Pancakes and tomato soup" },
];

// "What connects them?": Relate's ALL SHORTEST path selector between any two things, through reviewed facts only.
export default function ConnectPanel() {
  const [groups, setGroups] = useState<{ label: string; items: Option[] }[]>([]);
  const [a, setA] = useState(PAIRS[0].a);
  const [b, setB] = useState(PAIRS[0].b);
  const [res, setRes] = useState<Connection | null>(null);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    Promise.all([api.recipes(), api.ingredients(), api.allergens()]).then(([r, i, al]) => setGroups([
      { label: "Recipes", items: r.recipes.map((x) => ({ id: x.id, name: x.title })) },
      { label: "Ingredients", items: (i.ingredients ?? []).map((x) => ({ id: x.id, name: x.name })) },
      { label: "Allergens", items: al.allergens.map((x) => ({ id: x.id, name: x.name })) },
    ])).catch(() => undefined);
  }, []);

  const run = async (x = a, y = b) => {
    setBusy(true); setErr("");
    try { setRes(await api.connect(x, y)); } catch (e) { setErr((e as Error).message); setRes(null); } finally { setBusy(false); }
  };
  useEffect(() => { run(); /* first pair on arrival, so the panel is never empty */ }, []); // eslint-disable-line react-hooks/exhaustive-deps

  const pick = (p: (typeof PAIRS)[number]) => { setA(p.a); setB(p.b); run(p.a, p.b); };
  const select = (value: string, set: (v: string) => void, label: string) => (
    <label className="small">{label}
      <select value={value} onChange={(e) => set(e.target.value)}>
        {groups.length === 0 && <option value={value}>{value}</option>}
        {groups.map((g) => <optgroup key={g.label} label={g.label}>{g.items.map((o) => <option key={o.id} value={o.id}>{o.name}</option>)}</optgroup>)}
      </select>
    </label>
  );

  return (
    <section className="card connect">
      <h2>What connects them?</h2>
      <p className="muted small">Pick any two things and Relate finds every shortest chain of facts between them (<code>ALL SHORTEST</code>, up to 5 steps). Only reviewed facts count: a suggestion still waiting for review never connects anything.</p>
      <div className="row">{PAIRS.map((p) => <button key={p.label} className={"chip" + (a === p.a && b === p.b ? " on" : "")} onClick={() => pick(p)}>{p.label}</button>)}</div>
      <div className="row connect-form">
        {select(a, setA, "From")}
        {select(b, setB, "To")}
        <button className="btn" onClick={() => run()} disabled={busy || a === b}>{busy ? "Searching…" : "Find the connection"}</button>
      </div>
      {err && <div className="err" role="alert">{err}</div>}
      {res && (
        <div aria-live="polite">
          {res.paths.length === 0 ? (
            <p><b>No connection</b> between {res.from.name} and {res.to.name} within {res.max_hops} steps through reviewed facts.</p>
          ) : (
            <>
              <p className="small"><b>{res.paths.length} shortest {res.paths.length === 1 ? "chain" : "chains"}</b> of {res.hops} {res.hops === 1 ? "step" : "steps"} between {res.from.name} and {res.to.name}:</p>
              <ol className="paths">
                {res.paths.map((p, i) => (
                  <li key={i}>
                    {p.things.map((t, j) => (
                      <span key={t.key}>
                        {j > 0 && <span className="verb"> {p.verbs[j - 1]} </span>}
                        <span className="cy-node" style={{ borderColor: NODE_COLOR[t.label] ?? "#777" }}>{t.name}</span>
                      </span>
                    ))}
                  </li>
                ))}
              </ol>
              <p className="muted small">A chain shows how two things are linked, not that a swap fits a dish: the recipe page checks the dish kind before offering a swap.</p>
              <ResultGraph nodes={res.graph.nodes} edges={res.graph.edges} height={300} label={`Graph of the shortest paths: ${res.graph.nodes.length} nodes and ${res.graph.edges.length} relationships`} />
            </>
          )}
          <QueryPanel queries={res.queries} />
        </div>
      )}
    </section>
  );
}
