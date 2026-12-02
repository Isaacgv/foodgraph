import { useCallback, useEffect, useState } from "react";
import { api, type SearchResult } from "../api";
import type { Nav } from "../App";
import { QueryPanel } from "../components/bits";
import FoodRules from "../components/FoodRules";
import Pantry from "../components/Pantry";
import { emoji, eur } from "../ui";

export default function Explore({ nav }: { nav: Nav }) {
  const [res, setRes] = useState<SearchResult | null>(null);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const [staples, setStaples] = useState(true);
  const [minutes, setMinutes] = useState("");
  const [diet, setDiet] = useState("");
  const avoid = nav.avoid;
  const [budget, setBudget] = useState("");

  const run = useCallback(async () => {
    setBusy(true); setErr("");
    try {
      setRes(await api.search({
        pantry: nav.pantry.map((p) => (p.id ? { id: p.id } : { text: p.text })), assume_staples: staples,
        max_minutes: minutes ? +minutes : undefined, dietary: diet ? [diet] : [], exclude_allergens: avoid.filter((a) => a !== "colourings"), max_cost_per_serving: budget ? +budget : undefined,
      }));
    } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  }, [nav.pantry, staples, minutes, diet, avoid, budget]);
  useEffect(() => { if (nav.pantry.length) run(); else setRes(null); }, [run, nav.pantry.length]);

  return (
    <div className="grid">
      <section className="card">
        <h2>What can you cook?</h2>
        <Pantry items={nav.pantry} onChange={nav.setPantry} onDiscover={(q) => nav.go("discover", q)} />
        <details className="fold" open>
          <summary>Filters (time, budget, diet, allergies)</summary>
          <div className="grid cols">
            <div><label htmlFor="f-min">Time (minutes, at most)</label><input id="f-min" type="number" min={1} value={minutes} onChange={(e) => setMinutes(e.target.value)} /></div>
            <div><label htmlFor="f-bud">Cost per serving (€, at most)</label><input id="f-bud" type="number" min={0.1} step={0.1} value={budget} onChange={(e) => setBudget(e.target.value)} /></div>
            <div><label htmlFor="f-diet">Diet</label>
              <select id="f-diet" value={diet} onChange={(e) => setDiet(e.target.value)}><option value="">Any</option><option value="vegetarian">Vegetarian</option><option value="vegan">Vegan</option></select></div>
          </div>
          <FoodRules nav={nav} />
          <label className="row" style={{ fontWeight: 400 }}><input type="checkbox" checked={staples} onChange={(e) => setStaples(e.target.checked)} /> Assume I have salt and water</label>
          <p className="muted small">Diet and allergy filters are a guide, not a guarantee: always check the product label.</p>
        </details>
      </section>

      {err && <div className="err" role="alert">{err}</div>}
      {busy && <p>Searching…</p>}
      {res?.unresolved.map((u) => (
        <div key={u.text} className="note">“{u.text}” is not an ingredient in the graph, so it was left out of the search.{" "}
          <button className="link" onClick={() => nav.go("discover", u.text)}>Discover it</button></div>
      ))}
      {!nav.pantry.length && <p className="muted">Add ingredients above to rank recipes by what you can already cook.</p>}
      {res && res.results.length === 0 && nav.pantry.length > 0 && !busy && <div className="card">No recipe matches these ingredients and filters. Try removing a filter.</div>}
      <div className="grid cols">
        {res?.results.map((r) => (
          <article key={r.id} className="card">
            <div className="row spread"><span className="bigemoji" aria-hidden>{emoji(r.id)}</span><span className="tag ok">You have {r.matched.length} of {r.matched.length + r.missing.length}</span></div>
            <h3>{r.title}</h3>
            <div className="cover" aria-hidden><i style={{ width: `${r.coverage * 100}%` }} /></div>
            <p className="small muted" style={{ margin: "6px 0" }}>{r.minutes ? `${r.minutes} min · ` : ""}{r.servings} servings</p>
            <p className="small" style={{ margin: "4px 0" }}><b>You still need:</b> {r.missing.length ? r.missing.map((m) => m.name).join(", ") : "nothing"}</p>
            {r.could_substitute.map((s) => (
              <p key={s.substitution_id} className="small okbox">You can replace <b>{s.missing_name}</b> with <b>{s.use.join(" + ")}</b> (a swap with a source).</p>
            ))}
            <div className="row">
              {r.dietary_labels.map((d) => <span key={d} className="tag ok">{d}</span>)}
              {r.contains_allergens.map((a) => <span key={a} className="tag warn">contains {a}</span>)}
              <span className={"tag " + (r.cost_complete ? "ok" : "warn")}>{r.cost_per_serving_eur == null ? "price unknown" : `about ${eur(r.cost_per_serving_eur)} per serving${r.cost_complete ? "" : " (some prices unknown)"}`}</span>
            </div>
            <button className="btn small" style={{ marginTop: 10 }} onClick={() => nav.go("recipe", r.id)}>Open recipe</button>
          </article>
        ))}
      </div>
      {res && <p className="muted small">{res.note}</p>}
      <QueryPanel queries={res?.queries} />
    </div>
  );
}
