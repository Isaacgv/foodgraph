import type { Nav } from "../App";
import { FOOD_RULES } from "../ui";

// "My food rules": allergens, lactose and colourings. They filter recipes AND the products offered for each ingredient.
// A product with no label data is never offered while a rule is on: unknown is not safe.
export default function FoodRules({ nav, compact = false }: { nav: Nav; compact?: boolean }) {
  const on = nav.avoid;
  const toggle = (id: string) => nav.setAvoid(on.includes(id) ? on.filter((x) => x !== id) : [...on, id]);
  return (
    <div>
      <label>{compact ? "Avoid" : "Do you avoid anything? (allergies, lactose, colourings)"}</label>
      <div className="row" role="group" aria-label="Food rules">
        {FOOD_RULES.map((r) => <button key={r.id} className={"chip" + (on.includes(r.id) ? " on" : "")} aria-pressed={on.includes(r.id)} onClick={() => toggle(r.id)}>{on.includes(r.id) ? "✓ " : ""}{r.label}</button>)}
      </div>
      {on.length > 0 && !compact && <p className="small muted" style={{ margin: "6px 0 0" }}>Recipes with these ingredients are flagged, and we only suggest products whose label says they fit. Products with no label data are left out, because unknown is not safe. Always read the package.</p>}
    </div>
  );
}
