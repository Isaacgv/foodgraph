"""Draw a Cypher result as an interactive graph with Relate's own visualisation helper (relate.viz + neo4j-viz). Read-only.

    python scripts/explore_graph.py                       # the default view: why banana-for-egg is refused for pancakes but flax is allowed
    python scripts/explore_graph.py --view product        # a product, its ingredient, prices and stores
    python scripts/explore_graph.py --query "MATCH p = (:Recipe {id: 'rec_pancakes'})-[:REQUIRES]->()-[:REFERS_TO]->() RETURN p"
    python scripts/explore_graph.py --open                # also open the HTML in your browser

Writes a standalone HTML file (default: graph.html in the current folder). Needs the optional extra: pip install -e '.[viz]'.
The store is copied to a temporary file and opened read-only, so it is safe while the app is running.
"""
from __future__ import annotations

import argparse
import shutil
import sys
import tempfile
import webbrowser
from pathlib import Path

import relate
from relate import viz

ROOT = Path(__file__).resolve().parent.parent
CAPTION = {"Recipe": "title", "Ingredient": "name", "Substitution": "id", "CulinaryContext": "name", "Source": "title", "Product": "name", "PriceObservation": "name",
           "Store": "name", "Brand": "name", "RecipeIngredient": "name", "NutritionProfile": "name", "Contribution": "name", "Review": "name", "OriginClaim": "name"}
VIEWS = {
    "swaps": ("Why is banana-for-egg refused for pancakes but flax allowed? Swaps, the dishes they are valid for, and their sources.",
              "MATCH p = (i:Ingredient {id: 'ing_egg'})-[:HAS_SUBSTITUTION]->(s:Substitution)-[:VALID_FOR]->(c:CulinaryContext) RETURN p "
              "UNION MATCH p = (i:Ingredient {id: 'ing_egg'})-[:HAS_SUBSTITUTION]->(s:Substitution)-[:SUPPORTED_BY]->(e:Source) RETURN p "
              "UNION MATCH p = (r:Recipe)-[:IN_CONTEXT]->(c:CulinaryContext) WHERE r.id IN ['rec_pancakes', 'rec_banana_bread'] RETURN p"),
    "product": ("A product, the ingredient it instantiates, its dated prices and stores.",
                "MATCH p = (pr:Product {barcode: '5411188115366'})-[:INSTANCE_OF]->(i:Ingredient) RETURN p "
                "UNION MATCH p = (pr:Product {barcode: '5411188115366'})-[:HAS_PRICE]->(o:PriceObservation)-[:OBSERVED_AT]->(s:Store) RETURN p"),
    "journey": ("A 7-hop journey: a product on the shelf, the ingredient it instantiates, the recipes that use it, the dish kinds, the swaps valid there and the sources behind them.",
                "MATCH p = (pr:Product {barcode: '3414280077060'})-[:INSTANCE_OF]->(i:Ingredient)<-[:REFERS_TO]-(:RecipeIngredient)<-[:REQUIRES]-(r:Recipe)-[:IN_CONTEXT]->(c:CulinaryContext)"
                "<-[:VALID_FOR]-(s:Substitution {status: 'approved'})-[:SUPPORTED_BY]->(src:Source), (i)-[hs:HAS_SUBSTITUTION]->(s) RETURN p, hs"),
    "network": ("Which ingredients are used together: every recipe, its lines and its ingredients (salt and water left out).",
                "MATCH p = (r:Recipe)-[:REQUIRES]->(:RecipeIngredient)-[:REFERS_TO]->(i:Ingredient) WHERE NOT i.id IN ['ing_salt', 'ing_water'] RETURN p"),
    "overview": ("The knowledge core of the graph: recipes, ingredients, products, swaps, contexts, sources and reviews (prices, stores, brands and origin claims left out so it stays readable).",
                 "MATCH (a)-[r]->(b) WHERE NOT labels(a)[0] IN ['PriceObservation', 'Store', 'Brand', 'OriginClaim', 'RecipeIngredient', 'NutritionProfile'] "
                 "AND NOT labels(b)[0] IN ['PriceObservation', 'Store', 'Brand', 'OriginClaim', 'RecipeIngredient', 'NutritionProfile'] RETURN a, r, b"),
    "recipe": ("A recipe, its ingredients and the kind of dish.",
               "MATCH p = (r:Recipe {id: 'rec_pancakes'})-[:REQUIRES]->(:RecipeIngredient)-[:REFERS_TO]->(:Ingredient) RETURN p "
               "UNION MATCH p = (r:Recipe {id: 'rec_pancakes'})-[:IN_CONTEXT]->(:CulinaryContext) RETURN p"),
}


SOURCE_SHORT = {"src_ncsu_egg": "NC State", "src_uaex_egg": "Arkansas", "src_illinois_subs": "Illinois", "src_purdue_hhs784": "Purdue", "src_ucanr_subs": "UC ANR",
                "src_ciqual": "CIQUAL", "src_off": "Open Food Facts", "src_openprices": "Open Prices", "src_foodgraph_author": "Authors"}


def short_caption(n) -> str:
    """A few characters that fit inside a big node. Falls back to the first words of the current caption."""
    props, cap = n.properties or {}, str(n.caption or "")
    pid = str(props.get("id", ""))
    if pid.startswith("sub_"):
        return pid[4:].replace("_", " ")                       # sub_egg_flax -> "egg flax"
    if pid in SOURCE_SHORT:
        return SOURCE_SHORT[pid]
    if pid.startswith("ctx_"):
        return cap.split(",")[0].split(" and ")[0]             # "Cakes, muffins and quick breads" -> "Cakes"
    if "Product" in (n.properties or {}).get("_labels", []) or props.get("barcode"):
        return "Product"                                       # the legend already says what it is; the name is too long for a node
    words = cap.split()
    if props.get("servings") is not None and len(words) > 1 and words[0].lower() in {"fluffy", "simple"}:
        return words[1].capitalize()                           # "Fluffy pancakes" -> "Pancakes"
    if props.get("servings") is not None:
        return words[0]                                        # "Banana bread" -> "Banana"
    return cap if len(cap) <= 11 else cap[:10] + "…"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--view", choices=sorted(VIEWS), default="swaps")
    ap.add_argument("--query", help="your own Cypher; return paths (p) or nodes and relationships")
    ap.add_argument("--store", default=str(ROOT / "data" / "store" / "foodgraph.rl"))
    ap.add_argument("--out", default="graph.html")
    ap.add_argument("--height", default=None, help="canvas height, for example 720px or 100vh (default: the library's 600px)")
    ap.add_argument("--big", action="store_true", help="larger nodes and captions (for screen recordings)")
    ap.add_argument("--open", action="store_true")
    a = ap.parse_args()
    title, query = (("your query", a.query) if a.query else VIEWS[a.view])
    with tempfile.TemporaryDirectory() as tmp:
        copy = Path(tmp) / "copy.rl"
        shutil.copy(a.store, copy)
        conn = relate.connect(database=str(copy), read_only=True)
        try:
            rows = conn.execute(query).fetchall()
        finally:
            conn.close()
    try:
        vg = viz.to_visualization_graph(rows, node_caption=CAPTION)
    except ImportError:
        sys.exit("Install the optional visualisation extra first:  pip install -e '.[viz]'")
    if a.big:                                       # bigger nodes and short captions, readable in a screen recording
        for n in vg.nodes:
            n.size = 58
            n.caption_size = 3
            n.caption = short_caption(n)
    html = viz.render_html(vg, **({"height": a.height} if a.height else {}))                      # an IPython HTML object: the page is in .data
    Path(a.out).write_text(getattr(html, "data", html), encoding="utf-8")
    print(f"{title}\n{len(vg.nodes)} nodes, {len(vg.relationships)} relationships -> {a.out}")
    if a.open:
        webbrowser.open(Path(a.out).resolve().as_uri())


if __name__ == "__main__":
    main()
