"""Explore a FoodGraph Relate store with read-only Cypher, without the web app.

    python scripts/cypher.py --examples                 # list the ready-made queries
    python scripts/cypher.py --example 4                # run one
    python scripts/cypher.py "MATCH (i:Ingredient) RETURN i.id AS id, i.name AS name ORDER BY name"
    python scripts/cypher.py --param ing=ing_egg "MATCH (i:Ingredient {id: $ing})-[:HAS_SUBSTITUTION]->(s) RETURN s.id AS swap, s.status AS status"

The store defaults to data/store/foodgraph.rl (build it with `python -m backend.graph.seed data/store/foodgraph.rl`). It is copied to a temporary
file first, because Relate allows one process per .rl file and the API may have it open; the copy is opened READ-ONLY, so nothing here can
change your data. tests/test_cypher_examples.py runs every example, so this list cannot go stale.
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
import tempfile
from pathlib import Path

import relate

ROOT = Path(__file__).resolve().parent.parent

# (title, parameters, cypher)
EXAMPLES: list[tuple[str, dict, str]] = [
    ("What is in the graph? Nodes by label", {},
     "MATCH (n) RETURN labels(n)[0] AS label, count(*) AS nodes ORDER BY nodes DESC, label"),
    ("What kinds of relationships exist?", {},
     "MATCH ()-[r]->() RETURN type(r) AS relationship, count(*) AS links ORDER BY links DESC, relationship"),
    ("Recipes ranked by how much of each you already have (the pantry query the app runs)", {"pantry_ids": ["ing_flour_wheat", "ing_milk_semi", "ing_banana"]},
     "MATCH (r:Recipe)-[:REQUIRES]->(ri:RecipeIngredient)-[:REFERS_TO]->(i:Ingredient) WHERE coalesce(ri.optional, false) = false "
     "WITH r, collect(DISTINCT i.id) AS required WITH r, required, [x IN required WHERE x IN $pantry_ids] AS matched WHERE size(matched) > 0 "
     "RETURN r.title AS recipe, toFloat(size(matched)) / size(required) AS coverage, [x IN required WHERE NOT x IN $pantry_ids] AS missing "
     "ORDER BY coverage DESC, size(missing) ASC, recipe"),
    ("Which approved swaps for an egg are valid for pancakes? (context decides)", {"recipe": "rec_pancakes", "ing": "ing_egg"},
     "MATCH (r:Recipe {id: $recipe})-[:IN_CONTEXT]->(c:CulinaryContext)<-[:VALID_FOR]-(s:Substitution {status: 'approved'})<-[:HAS_SUBSTITUTION]-(:Ingredient {id: $ing}) "
     "MATCH (s)-[rep:REPLACEMENT]->(j:Ingredient) RETURN s.id AS swap, c.name AS valid_because_dish_is, j.name AS use, rep.note AS how_much ORDER BY swap, rep.idx"),
    ("Why is banana-for-egg refused for pancakes? Which dishes IS it valid for?", {"swap": "sub_egg_banana"},
     "MATCH (s:Substitution {id: $swap})-[:VALID_FOR]->(c:CulinaryContext) RETURN s.id AS swap, collect(c.name) AS only_valid_for"),
    ("Which sources support a swap?", {"swap": "sub_egg_flax"},
     "MATCH (s:Substitution {id: $swap})-[:SUPPORTED_BY]->(e:Source) RETURN e.publisher AS publisher, e.title AS page, e.url AS url ORDER BY publisher"),
    ("Real products that are instances of an ingredient, with how many dated prices each has", {"ing": "ing_milk_semi"},
     "MATCH (p:Product)-[:INSTANCE_OF]->(:Ingredient {id: $ing}) OPTIONAL MATCH (p)-[:HAS_PRICE]->(o:PriceObservation) "
     "RETURN p.name AS product, p.quantity_text AS pack, count(o) AS prices, min(o.amount) AS lowest, max(o.amount) AS highest ORDER BY product"),
    ("Price history of one product, oldest first, with its store", {"barcode": "5411188115366"},
     "MATCH (p:Product {barcode: $barcode})-[:HAS_PRICE]->(o:PriceObservation)-[:OBSERVED_AT]->(s:Store) "
     "RETURN o.observed_at AS date, o.amount AS eur, s.name AS store, s.city AS city ORDER BY date"),
    ("Products that declare milk but carry no lactose-free label (what the lactose rule removes)", {},
     "MATCH (p:Product) WHERE 'milk' IN p.allergens AND coalesce(p.lactose_free_label, false) = false RETURN p.name AS product, p.brand AS brand ORDER BY product LIMIT 15"),
    ("Products with a colourant (E100-E199) among their additives", {},
     "MATCH (p:Product) WHERE any(a IN p.additives WHERE a STARTS WITH 'e1') RETURN p.name AS product, p.additives AS additives ORDER BY product"),
    ("From a product to the recipes that use its ingredient (a 4-hop path)", {"barcode": "3450970120302"},
     "MATCH (:Product {barcode: $barcode})-[:INSTANCE_OF]->(i:Ingredient)<-[:REFERS_TO]-(:RecipeIngredient)<-[:REQUIRES]-(r:Recipe) RETURN i.name AS ingredient, r.title AS recipe ORDER BY recipe"),
    ("Suggestions waiting for review (pending, not used in recommendations)", {},
     "MATCH (q:Contribution)-[:PROPOSES]->(s:Substitution) WHERE q.status = 'pending' RETURN q.id AS contribution, s.name AS proposes, q.author AS author ORDER BY contribution"),
    ("Which ONE ingredient unlocks the most recipes? (a pantry-gap query: recipes missing exactly one thing)", {"pantry_ids": ["ing_flour_wheat", "ing_milk_semi", "ing_butter", "ing_sugar", "ing_salt", "ing_water", "ing_baking_powder"]},
     "MATCH (r:Recipe)-[:REQUIRES]->(ri:RecipeIngredient)-[:REFERS_TO]->(i:Ingredient) WHERE coalesce(ri.optional, false) = false "
     "WITH r, collect(DISTINCT i.id) AS required WITH r, [x IN required WHERE NOT x IN $pantry_ids] AS missing WHERE size(missing) = 1 "
     "UNWIND missing AS need MATCH (n:Ingredient {id: need}) "
     "RETURN n.name AS buy_this, count(r) AS recipes_it_unlocks, collect(r.title) AS which ORDER BY recipes_it_unlocks DESC, buy_this"),
    ("Which ingredients are used together most often? (the ingredient network, through shared recipes)", {},
     "MATCH (a:Ingredient)<-[:REFERS_TO]-(:RecipeIngredient)<-[:REQUIRES]-(r:Recipe)-[:REQUIRES]->(:RecipeIngredient)-[:REFERS_TO]->(b:Ingredient) "
     "WHERE a.id < b.id AND NOT a.id IN ['ing_salt', 'ing_water'] AND NOT b.id IN ['ing_salt', 'ing_water'] "
     "RETURN a.name AS ingredient, b.name AS used_together_with, count(DISTINCT r) AS recipes, collect(DISTINCT r.title) AS in_recipes "
     "ORDER BY recipes DESC, ingredient, used_together_with LIMIT 8"),
    ("A 7-hop journey: from a product on the shelf to the universities behind a swap that applies to a recipe using it", {"barcode": "3414280077060"},
     "MATCH (pr:Product {barcode: $barcode})-[:INSTANCE_OF]->(i:Ingredient)<-[:REFERS_TO]-(:RecipeIngredient)<-[:REQUIRES]-(r:Recipe)-[:IN_CONTEXT]->(c:CulinaryContext)"
     "<-[:VALID_FOR]-(s:Substitution {status: 'approved'})<-[:HAS_SUBSTITUTION]-(i) MATCH (s)-[:SUPPORTED_BY]->(src:Source) "
     "RETURN DISTINCT pr.name AS product, r.title AS recipe, c.name AS dish_kind, s.id AS swap, src.publisher AS publisher ORDER BY recipe, swap, publisher"),
]


def resolve(store: str | None) -> Path:
    p = Path(store) if store else ROOT / "data" / "store" / "foodgraph.rl"
    if not p.exists():
        sys.exit(f"Store not found: {p}. Build it first:\n  python -m backend.graph.seed data/store/foodgraph.rl")
    return p


def run(cypher: str, params: dict | None = None, store: str | None = None) -> list[dict]:
    with tempfile.TemporaryDirectory() as tmp:
        copy = Path(tmp) / "copy.rl"
        shutil.copy(resolve(store), copy)
        conn = relate.connect(database=str(copy), read_only=True)
        try:
            return [dict(r) for r in conn.execute(cypher, params or {}).fetchall()]
        finally:
            conn.close()


def show(rows: list[dict], limit: int) -> None:
    if not rows:
        print("(no rows)")
        return
    cols = list(rows[0])
    cell = lambda v: json.dumps(v, ensure_ascii=False) if isinstance(v, (list, dict)) else str(v)
    shown = rows[:limit]
    widths = [min(60, max(len(c), *(len(cell(r[c])) for r in shown))) for c in cols]
    line = lambda vals: "  ".join(v[:w].ljust(w) for v, w in zip(vals, widths))
    print(line(cols)); print(line(["-" * w for w in widths]))
    for r in shown:
        print(line([cell(r[c]) for c in cols]))
    print(f"({len(rows)} row{'s' if len(rows) != 1 else ''}{'' if len(rows) <= limit else f', showing {limit}'})")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("query", nargs="?", help="Cypher query (read-only)")
    ap.add_argument("--store", help="path to a .rl file (default data/store/foodgraph.rl)")
    ap.add_argument("--param", action="append", default=[], metavar="KEY=VALUE", help="query parameter, repeatable")
    ap.add_argument("--limit", type=int, default=40)
    ap.add_argument("--examples", action="store_true", help="list the ready-made queries")
    ap.add_argument("--example", type=int, metavar="N", help="run ready-made query number N")
    a = ap.parse_args()
    if a.examples:
        for i, (title, params, cy) in enumerate(EXAMPLES, 1):
            print(f"{i:>2}. {title}\n    {cy}" + (f"\n    params: {params}" if params else ""))
        return
    if a.example:
        title, params, cy = EXAMPLES[a.example - 1]
        print(f"# {title}\n# params: {params}\n{cy}\n")
        show(run(cy, params, a.store), a.limit)
        return
    if not a.query:
        ap.error("give a query, or use --examples / --example N")
    show(run(a.query, dict(p.split("=", 1) for p in a.param), a.store), a.limit)


if __name__ == "__main__":
    main()
