import { useEffect, useState } from "react";
import { api, type RecipeSummary } from "../api";
import type { Nav } from "../App";
import FoodRules from "../components/FoodRules";
import HeroGraph from "../components/HeroGraph";
import Pantry from "../components/Pantry";
import { emoji } from "../ui";

const EXAMPLES: { label: string; items: { id: string; name: string }[] }[] = [
  { label: "Flour, milk and bananas", items: [{ id: "ing_flour_wheat", name: "Wheat flour (T55)" }, { id: "ing_milk_semi", name: "Semi-skimmed milk" }, { id: "ing_banana", name: "Banana" }] },
  { label: "Pasta and tomatoes", items: [{ id: "ing_pasta", name: "Dry pasta" }, { id: "ing_tomato_canned", name: "Peeled tomatoes (canned)" }] },
];
const BARCODES = [{ code: "3450970120302", label: "Wheat flour T55" }, { code: "3450970006767", label: "Long-grain rice" }, { code: "3176571983008", label: "Semi-skimmed milk" }];

export default function Home({ nav }: { nav: Nav }) {
  const [recipes, setRecipes] = useState<RecipeSummary[]>([]);
  const [stats, setStats] = useState<{ nodes: Record<string, number>; relationships: number } | null>(null);
  useEffect(() => { api.recipes(true).then((r) => setRecipes(r.recipes.filter((x) => x.status !== "draft"))); api.stats().then(setStats); }, []);
  return (
    <div className="grid">
      <section className="hero">
        <h1>What can you cook, what does it cost, and what can you swap?</h1>
        <div className="hero-body">
          <div>
            <p>FoodGraph connects recipes, ingredients, real packaged products, nutrition and dated prices in one graph, and shows the evidence behind every suggestion.</p>
            <div className="row">
              <button className="btn" onClick={() => { nav.setPantry(EXAMPLES[0].items.map((i) => ({ ...i }))); nav.go("recipes"); }}>Try: flour, milk and bananas</button>
              <button className="btn alt" onClick={() => nav.go("recipe", "rec_banana_bread")}>Open banana bread</button>
            </div>
            <p className="hero-hint">One real chain from the graph. Click any part of it.</p>
          </div>
          <HeroGraph nav={nav} />
        </div>
      </section>

      <section className="card">
        <h2>What is in your kitchen?</h2>
        <Pantry items={nav.pantry} onChange={nav.setPantry} onDiscover={(q) => nav.go("discover", q)} hideLabel />
        <div style={{ marginTop: 10 }}><FoodRules nav={nav} /></div>
        <div className="row" style={{ marginTop: 10 }}>
          {EXAMPLES.map((e) => <button key={e.label} className="chip" onClick={() => nav.setPantry(e.items.map((i) => ({ ...i })))}>{e.label}</button>)}
          <button className="btn" disabled={!nav.pantry.length} onClick={() => nav.go("recipes")}>Find recipes</button>
        </div>
      </section>

      <section>
        <h2>Recipes</h2>
        <div className="grid cols">
          {recipes.map((r) => (
            <button key={r.id} className="card" style={{ textAlign: "left", cursor: "pointer" }} onClick={() => nav.go("recipe", r.id)}>
              <span className="bigemoji" aria-hidden>{emoji(r.id)}</span>
              <h3>{r.title}</h3>
              <span className="muted small">{r.servings} servings{r.minutes ? ` · ${r.minutes} min` : ""}</span>
              {r.cost_per_serving_eur != null && <span className="card-cost">{r.cost_complete ? "" : "at least "}€{r.cost_per_serving_eur.toFixed(2)} <span className="muted small">per serving</span></span>}
              <span className="card-tags">
                {r.dietary_labels?.map((d) => <span key={d} className="tag ok">{d}</span>)}
                {r.contains_allergens?.map((a) => <span key={a} className="tag warn">contains {a}</span>)}
              </span>
            </button>
          ))}
        </div>
      </section>

      <section className="grid cols">
        <div className="card">
          <h3>Try this</h3>
          <ol className="small" style={{ paddingLeft: 18, margin: 0 }}>
            <li><button className="link" onClick={() => nav.go("recipe", "rec_pancakes")}>Make pancakes for 2</button>, swap the egg, and watch calories and cost change. Banana is not proven for pancakes; flax is.</li>
            <li><button className="link" onClick={() => nav.go("community")}>Suggest a swap</button>, then act as the reviewer who approves it.</li>
            <li><button className="link" onClick={() => nav.go("discover", "avocado")}>Add a food</button> the app has never seen.</li>
          </ol>
        </div>
        <div className="card">
          <h3>Look up a product</h3>
          <div className="row">{BARCODES.map((b) => <button key={b.code} className="chip" onClick={() => nav.go("products", b.code)}>{b.label}</button>)}</div>
          <p className="muted small">Real supermarket products with their prices over time (France).</p>
        </div>
        {stats && (
          <div className="card">
            <h3>What is inside</h3>
            <p className="small">{stats.nodes.Product} real products · {stats.nodes.PriceObservation} supermarket prices · {stats.nodes.Recipe} recipes, all linked together ({stats.relationships.toLocaleString()} connections).</p>
            <button className="link" onClick={() => nav.go("graph", "rec_pancakes")}>See how it all connects</button>
          </div>
        )}
      </section>
    </div>
  );
}
