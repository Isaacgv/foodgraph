import { useCallback, useEffect, useRef, useState } from "react";
import { api, type Calc, type CostLine, type GEdge, type GNode } from "../api";
import type { Nav } from "../App";
import { Coverage, QueryPanel, Sources } from "../components/bits";
import FoodRules from "../components/FoodRules";
import GraphCanvas, { Legend } from "../components/GraphCanvas";
import { NUTRIENT_LABEL, emoji, eur, num, unitLabel } from "../ui";

type Tab = "cost" | "nutrition" | "graph" | "sources";
const BARS: { k: string; cls: string; max: number }[] = [
  { k: "protein_g", cls: "p", max: 40 }, { k: "carbs_g", cls: "c", max: 120 }, { k: "fat_g", cls: "", max: 60 }, { k: "sugars_g", cls: "s", max: 60 }, { k: "fiber_g", cls: "p", max: 15 }, { k: "salt_g", cls: "s", max: 6 },
];

export default function Recipe({ id, nav }: { id: string; nav: Nav }) {
  const [calc, setCalc] = useState<Calc | null>(null);
  const [servings, setServings] = useState<number | null>(null);
  const [subs, setSubs] = useState<Record<string, string>>({});
  const [products, setProducts] = useState<Record<string, string>>({});
  const [tab, setTab] = useState<Tab>("cost");
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const [sel, setSel] = useState<{ n: GNode; e: GEdge[] } | null>(null);
  const seq = useRef(0);

  useEffect(() => { setCalc(null); setServings(null); setSubs({}); setProducts({}); setErr(""); }, [id]);
  const recalc = useCallback(async () => {
    const mine = ++seq.current;
    setBusy(true); setErr("");
    try {
      const first = servings === null;
      const c = first ? await api.recipe(id) : await api.calc(id, { servings, substitutions: subs, products, avoid: nav.avoid });
      if (mine !== seq.current) return;
      setCalc(c); if (first) setServings(c.recipe.original_servings);
    } catch (e) { if (mine === seq.current) setErr((e as Error).message); } finally { if (mine === seq.current) setBusy(false); }
  }, [id, servings, subs, products, nav.avoid]);
  useEffect(() => { recalc(); }, [recalc]);

  if (err && !calc) return <div className="err" role="alert">{err} <button className="link" onClick={() => nav.go("recipes")}>Back to recipes</button></div>;
  if (!calc || servings === null) return <p>Loading recipe…</p>;
  const names = Object.fromEntries(calc.lines.map((l) => [l.ingredient_id, l.name]));
  const base = calc.baseline;
  const kcal = calc.nutrition.per_serving.kcal;
  const perServ = (calc.cost.consumed_eur / servings);
  const delta = (a: number, b: number | undefined) => (b === undefined ? null : a - b);
  const lineEntries = Object.entries(calc.substitution_options);

  return (
    <div className="ws">
      <section className="grid">
        <div className="card">
          <div className="row spread">
            <div><span className="bigemoji" aria-hidden>{emoji(id)}</span><h1>{calc.recipe.title}</h1>
              <span className="muted small">{calc.recipe.minutes ? `${calc.recipe.minutes} min · ` : ""}original recipe{calc.recipe.status === "draft" ? " · your draft" : ""}</span></div>
            <div>
              <label htmlFor="serv" className="sr-only">Servings</label>
              <div className="stepper" role="group" aria-label="Servings">
                <button aria-label="Fewer servings" onClick={() => setServings(Math.max(1, servings - 1))}>−</button>
                <span id="serv" aria-live="polite">{servings} <small>serv.</small></span>
                <button aria-label="More servings" onClick={() => setServings(Math.min(100, servings + 1))}>+</button>
              </div>
            </div>
          </div>
          <div className="row" style={{ marginTop: 8 }}>
            {calc.dietary_labels.map((d) => <span key={d} className="tag ok">{d}</span>)}
            {calc.contains_allergens.map((a) => <span key={a} className="tag warn">contains {a}</span>)}
          </div>
          <div style={{ marginTop: 10 }}><FoodRules nav={nav} compact /></div>
          {err && <div className="err" role="alert">{err}</div>}
          {calc.rule_conflicts.length > 0 && (
            <div className="note" role="alert"><b>Heads up, this recipe does not fit your food rules:</b> {calc.rule_conflicts.map((c) => `${c.name} (${c.rules.join(", ")})`).join("; ")}. Look for a swap below, or pick another recipe.</div>
          )}
          {nav.avoid.length > 0 && <p className="small muted" style={{ margin: "6px 0 0" }}>Food rules on: {nav.avoid.join(", ")}. Products that do not fit, or have no label data, are not offered.</p>}
        </div>

        <div className="card" aria-busy={busy}>
          <h2>Ingredients</h2>
          {calc.lines.map((l) => (
            <div key={l.ingredient_id + l.unit} className={"line" + (l.substituted_for ? " swapped" : "")}>
              <span className="em" aria-hidden>{emoji(l.ingredient_id)}</span>
              <div><b>{l.name}</b>{l.optional ? <span className="muted small"> (optional)</span> : null}
                <div className="muted small">{l.substituted_for ? <>replaces {names[l.substituted_for] ?? l.substituted_for.replace("ing_", "")} · {l.substitution_note}</> : l.preparation}{l.grams_note ? ` · ${l.grams_note}` : ""}</div></div>
              <div style={{ textAlign: "right" }}><b>{num(l.amount, l.amount < 10 ? 1 : 0)} {unitLabel(l.unit, l.amount)}</b>{l.unit !== "g" && l.grams != null ? <div className="muted small">≈ {num(l.grams)} g</div> : null}</div>
            </div>
          ))}
          {lineEntries.length > 0 && (
            <>
              <h3 style={{ marginTop: 14 }}>Swap an ingredient</h3>
              <p className="muted small" style={{ margin: "0 0 4px" }}>Only swaps backed by a source are offered for each dish.</p>
              {lineEntries.map(([lid, opts]) => {
                return (
                  <fieldset key={lid} style={{ border: 0, padding: 0, margin: "8px 0" }}>
                    <legend className="small"><b>Instead of {calc.swap_lines[lid]?.name}</b></legend>
                    <label className="subopt row" style={{ fontWeight: 400 }}><input type="radio" name={lid} checked={!subs[lid]} onChange={() => setSubs(({ [lid]: _x, ...rest }) => rest)} /> Keep the original</label>
                    {opts.map((o) => (
                      <div key={o.id} className={"subopt" + (subs[lid] === o.id ? " chosen" : "") + (o.valid_here ? "" : " nope")}>
                        <label className="row" style={{ fontWeight: 600 }}>
                          <input type="radio" name={lid} disabled={!o.valid_here} checked={subs[lid] === o.id} onChange={() => setSubs({ ...subs, [lid]: o.id })} />
                          {o.replacements.map((r) => r.name).join(" + ")}
                          {o.valid_here ? <span className="tag ok">Works here, with a source</span> : <span className="tag warn">Not proven for this dish</span>}
                        </label>
                        <div className="small">{o.replacements.map((r) => r.note).join("; ")}</div>
                        <details className="small"><summary>Why, trade-offs and sources</summary>
                          <div className="muted">Sourced for: {o.valid_for.join(", ")}.</div><div>Trade-offs: {o.limitations}</div>
                          <Sources sources={o.sources} />
                        </details>
                        {!o.valid_here && <div className="small">Think it works here? <button className="link" onClick={() => nav.go("community")}>Suggest it with a source</button>.</div>}
                      </div>
                    ))}
                  </fieldset>
                );
              })}
            </>
          )}
        </div>

        <div className="card">
          <h2>Method</h2>
          <ol style={{ paddingLeft: 20, margin: 0 }}>{calc.recipe.instructions.map((s, i) => <li key={i}>{s}</li>)}</ol>
          {calc.recipe.instructions.length === 0 && <p className="muted">No method written for this draft.</p>}
        </div>
      </section>

      <aside className="grid" aria-label="Results">
        <div className="card">
          <div className="metrics">
            <div className="metric"><span className="small muted">Calories per serving</span><b>{num(kcal)} kcal</b>
              {base && <span className={"small delta " + (kcal < base.nutrition.kcal ? "down" : "up")}>{kcal === base.nutrition.kcal ? "no change" : `${kcal < base.nutrition.kcal ? "−" : "+"}${num(Math.abs(delta(kcal, base.nutrition.kcal) ?? 0))} vs original`}</span>}</div>
            <div className="metric"><span className="small muted">Cost per serving</span><b>{eur(perServ)}</b>
              {base && <span className={"small delta " + (calc.cost.consumed_eur < base.consumed_eur ? "down" : "up")}>{calc.cost.consumed_eur === base.consumed_eur ? "no change" : `${calc.cost.consumed_eur < base.consumed_eur ? "−" : "+"}${eur(Math.abs((calc.cost.consumed_eur - base.consumed_eur) / servings))} vs original`}</span>}</div>
            <div className="metric"><span className="small muted">Cost of what you use</span><b>{eur(calc.cost.consumed_eur)}</b><Coverage have={calc.cost.coverage.priced} total={calc.cost.coverage.lines} label="prices known" /></div>
            <div className="metric"><span className="small muted">Shopping total (whole packs)</span><b>{eur(calc.cost.checkout_eur)}</b><span className="small muted">if you have nothing at home</span></div>
          </div>
          {!calc.cost.complete && <div className="note">Some ingredients have no known price, so this total is incomplete. They are not counted as free.</div>}
          {calc.warnings.map((w) => <div key={w} className="note">{w}</div>)}
          {calc.applied_substitutions.length > 0 && <div className="okbox">Recalculated with {calc.applied_substitutions.length} documented swap{calc.applied_substitutions.length > 1 ? "s" : ""}. Compared with the original recipe.</div>}
        </div>

        <div className="card">
          <div className="tabs" role="tablist" aria-label="Details">
            {(["cost", "nutrition", "graph", "sources"] as Tab[]).map((t) => <button key={t} role="tab" aria-selected={tab === t} onClick={() => setTab(t)}>{{ cost: "Cost & products", nutrition: "Nutrition", graph: "How it connects", sources: "Sources" }[t]}</button>)}
          </div>
          {tab === "cost" && <CostTab calc={calc} names={names} products={products} setProducts={setProducts} nav={nav} />}
          {tab === "nutrition" && <NutritionTab calc={calc} names={names} servings={servings} />}
          {tab === "graph" && (
            <div>
              <Legend />
              <GraphCanvas collapseLines focus={[id, ...calc.applied_substitutions.flatMap((a) => [a.substitution, a.from])]} highlight={calc.highlight.nodes} onSelect={(n, e) => setSel({ n, e })} refreshKey={Object.values(subs).join(",")} />
              <p className="small">Orange rings show the recipe, its ingredients{Object.keys(subs).length ? ", your swap and the sources behind it" : ""}. Choose a swap above to see its path light up.</p>
              {sel && <NodeCard sel={sel} close={() => setSel(null)} nav={nav} />}
            </div>
          )}
          {tab === "sources" && <SourcesTab calc={calc} />}
        </div>
        <QueryPanel queries={calc.queries} />
      </aside>
    </div>
  );
}

function NodeCard({ sel, close, nav }: { sel: { n: GNode; e: GEdge[] }; close: () => void; nav: Nav }) {
  const n = sel.n;
  const hide = new Set(["_labels", "instructions", "aliases", "values", "texts"]);
  return (
    <div className="card" style={{ marginTop: 8 }}>
      <div className="row spread"><b>{String(n.name ?? n.id)}</b><button className="link" onClick={close}>close</button></div>
      <span className="tag">{n._labels[0]}</span>
      <dl className="small" style={{ margin: "6px 0" }}>
        {Object.entries(n).filter(([k, v]) => !hide.has(k) && v !== null && v !== "" && typeof v !== "object").slice(0, 10).map(([k, v]) => <div key={k}><dt style={{ display: "inline", fontWeight: 700 }}>{k.replace(/_/g, " ")}: </dt><dd style={{ display: "inline", margin: 0 }}>{k === "url" ? <a href={String(v)} target="_blank" rel="noreferrer noopener">{String(v)}</a> : String(v)}</dd></div>)}
      </dl>
      {n._labels[0] === "Product" && <button className="btn small" onClick={() => nav.go("products", String(n.barcode))}>Open product</button>}
    </div>
  );
}

function CostTab({ calc, names, products, setProducts, nav }: { calc: Calc; names: Record<string, string>; products: Record<string, string>; setProducts: (p: Record<string, string>) => void; nav: Nav }) {
  return (
    <div>
      <p className="small muted">“Used” is the part of each pack the recipe needs; “Checkout” is the whole packs to buy. Prices come from real supermarket shelves (France), on different dates.</p>
      <table className="t">
        <thead><tr><th>Ingredient</th><th>Product</th><th>You use</th><th>You buy</th></tr></thead>
        <tbody>
          {calc.cost.lines.map((l: CostLine) => (
            <tr key={l.ingredient_id}>
              <td>{emoji(l.ingredient_id)} {names[l.ingredient_id]}</td>
              {l.status === "priced" ? (
                <>
                  <td>
                    <label className="sr-only" htmlFor={"p-" + l.ingredient_id}>Product for {names[l.ingredient_id]}</label>
                    <select id={"p-" + l.ingredient_id} value={l.barcode} onChange={(e) => setProducts({ ...products, [l.ingredient_id]: e.target.value })}>
                      {l.options!.map((o) => <option key={o.barcode} value={o.barcode}>{o.name.slice(0, 34)} · {o.pack} · {eur(o.price)}</option>)}
                    </select>
                    <div className="muted small" title={`${l.chosen_by}; ${l.price!.basis}`}>{eur(l.price!.price)} per pack · {l.price!.stores[0] ?? "store not named"} · {new Date(l.price!.newest).toLocaleDateString("en-GB", { month: "short", year: "numeric" })}{l.price!.old ? " · old price" : ""} <button className="link" onClick={() => nav.go("products", l.barcode)}>details</button></div>
                  </td>
                  <td>{eur(l.consumed_eur)}</td><td>{eur(l.checkout_eur)}<div className="muted small">{l.packs} × {l.pack}</div></td>
                </>
              ) : <td colSpan={3}><span className="tag warn">{l.status === "not_tracked" ? "free" : "price unknown"}</span> <span className="small muted">{l.status === "not_tracked" ? "tap water is not priced" : "no price found for this ingredient"}</span></td>}
            </tr>
          ))}
        </tbody>
      </table>
      
    </div>
  );
}

function NutritionTab({ calc, names, servings }: { calc: Calc; names: Record<string, string>; servings: number }) {
  const n = calc.nutrition;
  const gaps = n.gaps.reduce<Record<string, string[]>>((a, g) => { (a[g.nutrient] ??= []).push(`${names[g.ingredient_id]}: ${g.reason}`); return a; }, {});
  return (
    <div>
      <div className="row spread"><b>Per serving ({servings} servings)</b><Coverage have={n.coverage.kcal.lines_with_value} total={n.coverage.kcal.lines} label="ingredients with energy data" /></div>
      <div className="bar"><span>Energy</span><div className="track" aria-hidden><div className="fill" style={{ width: `${Math.min(100, (n.per_serving.kcal / 800) * 100)}%` }} /></div><b>{num(n.per_serving.kcal)} kcal</b></div>
      {BARS.map((b) => {
        const cv = n.coverage[b.k];
        return (
          <div className="bar" key={b.k}><span>{NUTRIENT_LABEL[b.k].replace(/ \(.*/, "")}</span>
            <div className="track" aria-hidden><div className={"fill " + b.cls} style={{ width: `${Math.min(100, ((n.per_serving[b.k] ?? 0) / b.max) * 100)}%` }} /></div>
            <b>{num(n.per_serving[b.k], 1)} g{cv.lines_with_value < cv.lines ? " *" : ""}</b></div>
        );
      })}
      {Object.keys(gaps).length > 0 && <div className="note">* Incomplete: some values are missing in the source, so these totals are lower bounds, not exact.
        <ul className="small">{Object.entries(gaps).slice(0, 5).map(([k, v]) => <li key={k}>{NUTRIENT_LABEL[k] ?? k}: {v.slice(0, 2).join("; ")}</li>)}</ul></div>}
      <p className="small muted">{n.note} Source: CIQUAL 2025 (Anses).</p>
    </div>
  );
}

function SourcesTab({ calc }: { calc: Calc }) {
  return (
    <div className="small">
      <p>Calculation <code>{calc.calculation_version}</code> on dataset <code>{calc.dataset}</code>. Source ids used: {calc.source_ids.join(", ")}.</p>
      <ul>
        <li><b>Nutrition:</b> CIQUAL 2025, Anses (Licence Ouverte / Etalab 2.0).</li>
        <li><b>Products:</b> Open Food Facts (ODbL), crowd-sourced; shown as declared.</li>
        <li><b>Prices:</b> Open Prices (ODbL), dated observations in France.</li>
        <li><b>Recipe:</b> original text written for the project (CC0); quantities are typical, not copied.</li>
        <li><b>Conversions:</b> densities and piece weights are assumptions flagged on the line (for example 1 egg = 58 g, size M).</li>
      </ul>
      {Object.values(calc.substitution_options).flat().filter((o, i, a) => a.findIndex((x) => x.id === o.id) === i).map((o) => (
        <div key={o.id}><b>{o.replacements.map((r) => r.name).join(" + ")}</b> ({o.status}): <Sources sources={o.sources} /></div>
      ))}
    </div>
  );
}
