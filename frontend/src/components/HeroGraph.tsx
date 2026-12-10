import type { Nav } from "../App";

// A real chain from the graph (checked against data/store/foodgraph.rl): banana → banana bread → wheat flour → a shelf product → its dated price,
// and banana bread → egg → the documented egg-for-banana swap → the three university extensions behind it. Each node opens where it lives in the app.
type N = { id: string; x: number; y: number; label: string; kind: "pantry" | "recipe" | "ingredient" | "product" | "price" | "swap" | "source"; go: (nav: Nav) => void; name: string };
const NODES: N[] = [
  { id: "banana", x: 52, y: 170, label: "Banana", kind: "pantry", name: "Banana, in your pantry: find recipes with it", go: (n) => { n.setPantry([{ id: "ing_banana", name: "Banana" }]); n.go("recipes"); } },
  { id: "bread", x: 215, y: 170, label: "Banana bread", kind: "recipe", name: "Banana bread: open the recipe", go: (n) => n.go("recipe", "rec_banana_bread") },
  { id: "flour", x: 380, y: 50, label: "Wheat flour", kind: "ingredient", name: "Wheat flour: see it in the graph", go: (n) => n.go("graph", "ing_flour_wheat") },
  { id: "product", x: 592, y: 50, label: "Farine de blé T55", kind: "product", name: "Farine de blé Type 55 (Eco+): open the product", go: (n) => n.go("products", "3450970120302") },
  { id: "price", x: 592, y: 120, label: "€0.54 · 25 Oct 2026", kind: "price", name: "Its price, €0.54 on 25 October 2026: open the price history", go: (n) => n.go("products", "3450970120302") },
  { id: "egg", x: 380, y: 262, label: "Egg", kind: "ingredient", name: "Egg: see it in the graph", go: (n) => n.go("graph", "ing_egg") },
  { id: "swap", x: 592, y: 262, label: "Egg → banana", kind: "swap", name: "The documented egg-for-banana swap: see it in the graph", go: (n) => n.go("graph", "sub_egg_banana") },
  { id: "src", x: 592, y: 330, label: "3 university sources", kind: "source", name: "Three university extensions back this swap: see them in the graph", go: (n) => n.go("graph", "sub_egg_banana") },
];
const EDGES: [string, string, string][] = [
  ["banana", "bread", "used in"], ["bread", "flour", "needs"], ["flour", "product", "sold as"], ["product", "price", "priced"],
  ["bread", "egg", "needs"], ["egg", "swap", "can swap"], ["swap", "src", "backed by"],
];
const at = (id: string) => NODES.find((n) => n.id === id)!;
const width = (s: string) => Math.round(s.length * 7.9 + 26);

export default function HeroGraph({ nav }: { nav: Nav }) {
  return (
    <svg className="hero-graph" viewBox="0 0 700 360" role="group" aria-label="A real chain from the graph: banana, banana bread, wheat flour, a product on the shelf, its dated price, and the documented egg-for-banana swap with its sources. Each item opens it in the app.">
      {EDGES.map(([a, b, label], i) => {
        const p = at(a), q = at(b);
        const mx = (p.x + q.x) / 2, my = (p.y + q.y) / 2;
        return (
          <g key={a + b} className="hg-edge" style={{ animationDelay: `${0.25 + i * 0.22}s` }} aria-hidden>
            <line x1={p.x} y1={p.y} x2={q.x} y2={q.y} />
            <text x={mx + (p.y === q.y ? 0 : p.x === q.x ? 8 : -12)} y={my + (p.y === q.y ? -10 : 4)} textAnchor={p.y === q.y ? "middle" : p.x === q.x ? "start" : "end"}>{label}</text>
          </g>
        );
      })}
      {NODES.map((n, i) => {
        const w = width(n.label);
        return (
          <g key={n.id} className={`hg-node hg-${n.kind}`} style={{ animationDelay: `${i * 0.22}s` }} role="button" tabIndex={0} aria-label={n.name}
            onClick={() => n.go(nav)} onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); n.go(nav); } }}>
            <rect x={n.x - w / 2} y={n.y - 17} width={w} height={34} rx={17} />
            <text x={n.x} y={n.y + 5} textAnchor="middle">{n.label}</text>
          </g>
        );
      })}
    </svg>
  );
}
