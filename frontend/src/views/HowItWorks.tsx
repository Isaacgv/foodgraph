import { useEffect, useState } from "react";
import { api } from "../api";
import type { Nav } from "../App";

interface Block { id: string; col: number; title: string; text: string; link?: { label: string; v: Parameters<Nav["go"]>[0]; p?: string } }

const BLOCKS: Block[] = [
  { id: "ciqual", col: 0, title: "CIQUAL nutrition", text: "The French food composition table (Anses). It gives calories, protein, fat, carbs, sugar, fibre and salt per 100 g for each ingredient. Missing values stay missing." },
  { id: "off", col: 0, title: "Open Food Facts", text: "Real supermarket products: name, brand, pack size, allergens, additives and labels such as lactose-free. Crowd-sourced, so it is shown as declared.", link: { label: "Open a product", v: "products", p: "5411188115366" } },
  { id: "prices", col: 0, title: "Open Prices", text: "Real shelf prices with date and store, France only. Each product keeps its own price history.", link: { label: "See a price history", v: "products", p: "3176571983008" } },
  { id: "uni", col: 0, title: "University swaps", text: "Ingredient swaps from university extension pages (NC State, Arkansas, Illinois, NDSU via Purdue, UC Cooperative Extension). A swap is only offered for the dishes its source covers." },
  { id: "recipes", col: 1, title: "Recipes", text: "Original recipes linked to their ingredients and to the kind of dish they are (pancake, quick bread…).", link: { label: "Open a recipe", v: "recipe", p: "rec_pancakes" } },
  { id: "ingredients", col: 1, title: "Ingredients", text: "One canonical ingredient per food, with aliases in several languages. Foods you add get their own node, marked pending review.", link: { label: "Add a food", v: "discover", p: "avocado" } },
  { id: "products", col: 1, title: "Products + prices", text: "Each product is an instance of an ingredient and carries its prices, stores, allergens and additives. Food rules choose among them." },
  { id: "swaps", col: 1, title: "Swaps + sources", text: "A swap connects two ingredients, the dishes where it works, its trade-offs and its sources. Suggestions stay dashed until a reviewer approves them.", link: { label: "Suggest a swap", v: "community" } },
  { id: "ranked", col: 2, title: "Ranked recipes", text: "Recipes ordered by how much of each you already have, with what is missing and which sourced swaps could fill the gap.", link: { label: "Try your pantry", v: "recipes" } },
  { id: "calc", col: 2, title: "Nutrition + cost", text: "Servings scale every quantity; nutrition and cost recalculate. Missing values are flagged, never counted as zero. Cost is shown for what you use and for whole packs." },
  { id: "safe", col: 2, title: "Safe products", text: "With a food rule on (an allergen, lactose or colourings), only products whose label fits are offered. No label data means not offered: unknown is not safe." },
  { id: "review", col: 2, title: "Reviewed swaps", text: "A second person approves or rejects each suggestion with a reason. Approval changes the graph in one transaction and the swap becomes usable.", link: { label: "Open the review queue", v: "community" } },
];
const COLS = ["Real sources", "Relate graph", "What you get"];
const FLOW: Record<string, string[]> = { ciqual: ["ingredients", "calc"], off: ["products", "safe"], prices: ["products", "calc"], uni: ["swaps", "review"], recipes: ["ranked"], ingredients: ["ranked", "calc"], products: ["safe", "calc"], swaps: ["review", "ranked"] };

// Interactive block diagram: tap a block to see what it does and which other blocks it feeds.
export default function HowItWorks({ nav }: { nav: Nav }) {
  const [sel, setSel] = useState("prices");
  const [stats, setStats] = useState<{ nodes: Record<string, number>; relationships: number } | null>(null);
  useEffect(() => { api.stats().then(setStats); }, []);
  const b = BLOCKS.find((x) => x.id === sel)!;
  const feeds = new Set([sel, ...(FLOW[sel] ?? []), ...Object.entries(FLOW).filter(([, to]) => to.includes(sel)).map(([k]) => k)]);
  return (
    <div className="grid reading">
      <section className="card">
        <h2>How it works</h2>
        <p className="muted small">Real data goes into a graph (Relate); the app reads the graph to answer. Tap a block to see what it does and what it connects to.</p>
        <div className="diagram" role="group" aria-label="Block diagram">
          {COLS.map((c, i) => (
            <div key={c} className={"dcol c" + i}>
              <h3>{c}{i === 1 && stats ? <span className="muted small"> · {stats.relationships.toLocaleString()} links</span> : null}</h3>
              {BLOCKS.filter((x) => x.col === i).map((x) => (
                <button key={x.id} className={"dnode c" + i + (sel === x.id ? " on" : feeds.has(x.id) ? " linked" : "")} aria-pressed={sel === x.id} onClick={() => setSel(x.id)}>{x.title}</button>
              ))}
            </div>
          ))}
        </div>
        <div className="note" style={{ background: "#e2f2e8", color: "#14452d" }} aria-live="polite">
          <b>{b.title}.</b> {b.text}
          {b.link && <> <button className="link" onClick={() => nav.go(b.link!.v, b.link!.p)}>{b.link.label}</button></>}
        </div>
        <p className="small muted">Highlighted blocks are the ones connected to the one you chose.</p>
      </section>
    </div>
  );
}
