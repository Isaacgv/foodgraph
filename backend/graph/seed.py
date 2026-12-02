"""Build a Relate store from the seed files and processed CSVs. Idempotent (MERGE on stable ids); labels and relationship types are fixed.

  python -m backend.graph.seed [store_path]      # default data/store/foodgraph.rl
"""
from __future__ import annotations

import csv
import html
import json
import re
import sys
from pathlib import Path

import relate

ROOT = Path(__file__).resolve().parent.parent.parent
SEED, PROC = ROOT / "data" / "seed", ROOT / "data" / "processed"
ALLERGEN_ALIAS = {"eggs": "egg"}   # Open Food Facts says "eggs"; the app says "egg"
# The 14 allergens EU law requires on labels (Regulation 1169/2011, Annex II), with Open Food Facts' tag names. Only these become
# Allergen nodes; any other tag a label carries stays as declared text on the product.
ALLERGENS = {"gluten": "Gluten (cereals)", "crustaceans": "Crustaceans", "egg": "Egg", "fish": "Fish", "peanuts": "Peanuts", "soybeans": "Soy",
             "milk": "Milk", "nuts": "Tree nuts", "celery": "Celery", "mustard": "Mustard", "sesame-seeds": "Sesame", "sulphur-dioxide-and-sulphites": "Sulphites",
             "lupin": "Lupin", "molluscs": "Molluscs"}
LABELS = ["Allergen", "Ingredient", "Recipe", "RecipeIngredient", "Product", "NutritionProfile", "PriceObservation", "Store", "Brand", "OriginClaim",
          "Substitution", "CulinaryContext", "Source", "Contribution", "Review"]


def slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", s.lower()).strip("_")[:60]


def num(v):
    try:
        return float(v) if v not in ("", None) else None
    except ValueError:
        return None


def link_allergens(run, barcode: str, declared: list[str], traces: list[str]) -> None:
    """Product -DECLARES_ALLERGEN-> Allergen for what the label declares, -MAY_CONTAIN-> for "may contain traces of"."""
    for rel, codes in (("DECLARES_ALLERGEN", declared), ("MAY_CONTAIN", traces)):
        for code in sorted({c for c in codes if c in ALLERGENS}):
            run(f"MATCH (p:Product {{barcode:$b}}), (a:Allergen {{id:$a}}) MERGE (p)-[:{rel}]->(a)", {"b": barcode, "a": "allergen_" + code})


def seed(store: str) -> dict:
    ings = json.loads((SEED / "ingredients.json").read_text())["ingredients"]
    recipes = json.loads((SEED / "recipes.json").read_text())
    subs = json.loads((SEED / "substitutions.json").read_text())
    sources = json.loads((SEED / "sources.json").read_text())["sources"]
    nutrition = list(csv.DictReader(open(PROC / "nutrition.csv", encoding="utf-8")))
    products = list(csv.DictReader(open(PROC / "products.csv", encoding="utf-8")))
    for p in products:                      # Open Food Facts text can carry HTML entities
        p["name"], p["brand"] = html.unescape(p["name"]), html.unescape(p["brand"])
    prices = list(csv.DictReader(open(PROC / "price_observations.csv", encoding="utf-8")))
    c = relate.connect(database=store)
    for lab in LABELS:
        key = "barcode" if lab == "Product" else "id"
        c.execute(f"CREATE CONSTRAINT {lab.lower()}_{key} IF NOT EXISTS FOR (n:{lab}) REQUIRE n.{key} IS UNIQUE")
    c.execute("CREATE FULLTEXT INDEX ingredient_search IF NOT EXISTS FOR (n:Ingredient) ON EACH [n.name, n.aliases]")
    c.autocommit = False
    run = c.execute

    for s in sources:
        run("MERGE (n:Source {id:$id}) SET n.name=$title, n.title=$title, n.publisher=$publisher, n.url=$url, n.license=$license, n.kind=$kind, n.retrieved=$retrieved, n.note=$note", s)
    for ctx in recipes["contexts"]:
        run("MERGE (n:CulinaryContext {id:$id}) SET n.name=$name, n.dish_type=$dish_type, n.culinary_function=$function", ctx)
    for code, name in ALLERGENS.items():
        run("MERGE (a:Allergen {id:$id}) SET a.code=$code, a.name=$name, a.regulation='EU 1169/2011 Annex II'", {"id": "allergen_" + code, "code": code, "name": name})
    for i in ings:
        run("MERGE (n:Ingredient {id:$id}) SET n.name=$name, n.category=$category, n.aliases=$aliases, n.dietary=$dietary, n.allergens=$allergens, n.g_per_ml=$g_per_ml, n.unit=$unit, n.unit_g=$unit_g, n.status='approved', n.ignore_price=$ign",
            {**{k: i.get(k) for k in ("id", "name", "category", "dietary", "allergens", "g_per_ml", "unit", "unit_g")}, "aliases": i["aliases"], "ign": bool(i.get("ignore_price"))})
        for code in i.get("allergens", []):
            run("MATCH (n:Ingredient {id:$i}), (a:Allergen {id:$a}) MERGE (n)-[:CONTAINS_ALLERGEN]->(a)", {"i": i["id"], "a": "allergen_" + code})
    for n in nutrition:
        pid = "nut_" + n["ingredient_id"]
        props = {k: num(n[k]) for k in ("kcal", "protein_g", "carbs_g", "fat_g", "sugars_g", "fiber_g", "saturated_fat_g", "salt_g")}
        texts = {k + "_text": n[k + "_text"] for k in ("kcal", "protein_g", "carbs_g", "fat_g", "sugars_g", "fiber_g", "saturated_fat_g", "salt_g") if n[k + "_text"]}
        run("MERGE (p:NutritionProfile {id:$id}) SET p.name=$name, p.basis_g=100, p.preparation_state=$prep, p.ciqual_code=$code, p.values=$values, p.texts=$texts",
            {"id": pid, "name": "CIQUAL: " + n["ciqual_name"], "prep": n["preparation_state"], "code": n["ciqual_code"], "values": json.dumps({k: v for k, v in props.items() if v is not None}), "texts": json.dumps(texts)})
        run("MATCH (i:Ingredient {id:$i}), (p:NutritionProfile {id:$p}), (s:Source {id:'src_ciqual'}) MERGE (i)-[:HAS_PROFILE]->(p) MERGE (p)-[:SUPPORTED_BY]->(s)", {"i": n["ingredient_id"], "p": pid})
    for r in recipes["recipes"]:
        run("MERGE (n:Recipe {id:$id}) SET n.name=$title, n.title=$title, n.servings=$servings, n.cuisine=$cuisine, n.minutes=$minutes, n.instructions=$ins, n.license=$license",
            {"id": r["id"], "title": r["title"], "servings": r["servings"], "cuisine": r["cuisine"], "minutes": r["minutes"], "ins": r["instructions"], "license": r["license"]})
        run("MATCH (r:Recipe {id:$r}), (s:Source {id:'src_foodgraph_author'}) MERGE (r)-[:SUPPORTED_BY]->(s)", {"r": r["id"]})
        for cx in r["contexts"]:
            run("MATCH (r:Recipe {id:$r}), (c:CulinaryContext {id:$c}) MERGE (r)-[:IN_CONTEXT]->(c)", {"r": r["id"], "c": cx})
        for k, x in enumerate(r["ingredients"]):
            rid = f"{r['id']}_{k}"
            run("MERGE (n:RecipeIngredient {id:$id}) SET n.name=$name, n.amount=$amount, n.unit=$unit, n.optional=$opt, n.preparation=$prep",
                {"id": rid, "name": f"{x['amount']} {x['unit']}", "amount": x["amount"], "unit": x["unit"], "opt": bool(x.get("optional")), "prep": x.get("preparation")})
            run("MATCH (r:Recipe {id:$r}), (ri:RecipeIngredient {id:$ri}), (i:Ingredient {id:$i}) MERGE (r)-[:REQUIRES]->(ri) MERGE (ri)-[:REFERS_TO]->(i)", {"r": r["id"], "ri": rid, "i": x["ing"]})
            for cx in x.get("contexts", []):
                run("MATCH (ri:RecipeIngredient {id:$ri}), (c:CulinaryContext {id:$c}) MERGE (ri)-[:IN_CONTEXT]->(c)", {"ri": rid, "c": cx})
    stores = {}
    for p in products:
        brand = p["brand"]
        run("MERGE (n:Product {barcode:$barcode}) SET n.id=$id, n.name=$name, n.brand=$brand, n.package_quantity=$pq, n.package_unit=$pu, n.quantity_text=$qt, n.kcal_100=$kcal, n.protein_100=$prot, n.carbs_100=$carbs, n.fat_100=$fat, n.sugars_100=$sug, n.salt_100=$salt, n.fiber_100=$fib, n.allergens=$all, n.traces=$tr, n.additives=$adds, n.lactose_free_label=$lf, n.colourings_free_label=$cf, n.allergens_declared=$ad, n.labels=$labels, n.countries=$countries, n.nova=$nova, n.nutriscore=$ns, n.retrieved=$ret",
            {"barcode": p["barcode"], "id": "prod_" + p["barcode"], "name": p["name"], "brand": brand, "pq": num(p["package_quantity"]), "pu": p["package_unit"], "qt": p["quantity_text"],
             "kcal": num(p["kcal_100"]), "prot": num(p["protein_100"]), "carbs": num(p["carbs_100"]), "fat": num(p["fat_100"]), "sug": num(p["sugars_100"]), "salt": num(p["salt_100"]), "fib": num(p["fiber_100"]),
             "all": [ALLERGEN_ALIAS.get(x, x) for x in p["allergens"].split(";") if x and x != "none"], "tr": [ALLERGEN_ALIAS.get(x, x) for x in p["traces"].split(";") if x and x != "none"],
             "adds": [x for x in p["additives"].split(";") if x], "lf": "no-lactose" in p["labels"] or "lactose-free" in p["labels"], "cf": "no-colorings" in p["labels"] or "no-colourings" in p["labels"], "ad": bool(p["allergens"] or p["ingredients_text"]),
             "labels": [x for x in p["labels"].split(";") if x], "countries": [x for x in p["countries"].split(";") if x], "nova": num(p["nova"]), "ns": p["nutriscore"], "ret": p["retrieved"]})
        run("MATCH (p:Product {barcode:$b}), (i:Ingredient {id:$i}), (s:Source {id:'src_off'}) MERGE (p)-[:INSTANCE_OF]->(i) MERGE (p)-[:SUPPORTED_BY]->(s)", {"b": p["barcode"], "i": p["ingredient_id"]})
        link_allergens(run, p["barcode"], [ALLERGEN_ALIAS.get(x, x) for x in p["allergens"].split(";")], [ALLERGEN_ALIAS.get(x, x) for x in p["traces"].split(";")])
        if brand:
            run("MERGE (b:Brand {id:$id}) SET b.name=$name", {"id": "brand_" + slug(brand), "name": brand})
            run("MATCH (p:Product {barcode:$b}), (b:Brand {id:$id}) MERGE (p)-[:HAS_BRAND]->(b)", {"b": p["barcode"], "id": "brand_" + slug(brand)})
        orig = p["origins"].strip()
        if orig:
            run("MERGE (o:OriginClaim {id:$id}) SET o.name=$name, o.origin_type='ingredient origin declared on the label (Open Food Facts)', o.text=$text, o.status='declared', o.observed_at=$ret",
                {"id": "origin_" + p["barcode"], "name": "Declared origin: " + orig[:60], "text": orig, "ret": p["retrieved"]})
            run("MATCH (p:Product {barcode:$b}), (o:OriginClaim {id:$id}) MERGE (p)-[:HAS_ORIGIN_CLAIM]->(o)", {"b": p["barcode"], "id": "origin_" + p["barcode"]})
    for x in prices:
        sid = "store_" + slug(f"{x['store']}_{x['city']}") if x["store"] else "store_unknown"
        if sid not in stores:
            stores[sid] = True
            run("MERGE (s:Store {id:$id}) SET s.name=$name, s.city=$city, s.country='FR'", {"id": sid, "name": x["store"] or "Store not named", "city": x["city"]})
        run("MERGE (o:PriceObservation {id:$id}) SET o.name=$name, o.amount=$amount, o.currency=$cur, o.observed_at=$date, o.discounted=$disc, o.source_id='src_openprices'",
            {"id": "price_" + x["price_id"], "name": f"{x['price']} EUR on {x['date']}", "amount": float(x["price"]), "cur": x["currency"], "date": x["date"], "disc": x["price_is_discounted"] == "True"})
        run("MATCH (p:Product {barcode:$b}), (o:PriceObservation {id:$id}), (s:Store {id:$s}) MERGE (p)-[:HAS_PRICE]->(o) MERGE (o)-[:OBSERVED_AT]->(s)", {"b": x["barcode"], "id": "price_" + x["price_id"], "s": sid})
    all_subs = [(s, "approved", None) for s in subs["substitutions"]] + [(s, "pending", s) for s in subs["contributions_fixture"]]
    for s, status, contrib in all_subs:
        run("MERGE (n:Substitution {id:$id}) SET n.name=$name, n.status=$status, n.function=$fn, n.limitations=$lim, n.revision=1",
            {"id": s.get("id"), "name": "Substitute " + s["ingredient"].removeprefix("ing_") + " with " + " + ".join(x["ing"].removeprefix("ing_") for x in s["replacements"]), "status": status, "fn": s["function"], "lim": s.get("limitations") or s.get("evidence_note", "")})
        run("MATCH (i:Ingredient {id:$i}), (s:Substitution {id:$s}) MERGE (i)-[:HAS_SUBSTITUTION]->(s)", {"i": s["ingredient"], "s": s["id"]})
        for k, rep in enumerate(s["replacements"]):
            run("MATCH (s:Substitution {id:$s}), (j:Ingredient {id:$j}) MERGE (s)-[r:REPLACEMENT {idx:$k}]->(j) SET r.ml_per_unit=$mpu, r.volume_ratio=$vr, r.note=$note",
                {"s": s["id"], "j": rep["ing"], "k": k, "mpu": rep.get("ml_per_unit"), "vr": rep.get("volume_ratio"), "note": rep.get("note", "")})
        for cx in s["contexts"]:
            run("MATCH (s:Substitution {id:$s}), (c:CulinaryContext {id:$c}) MERGE (s)-[:VALID_FOR]->(c)", {"s": s["id"], "c": cx})
        for src in s["sources"]:
            run("MATCH (s:Substitution {id:$s}), (e:Source {id:$e}) MERGE (s)-[:SUPPORTED_BY]->(e)", {"s": s["id"], "e": src})
        if contrib:
            cid = "contribution_" + s["id"].removeprefix("con_")
            run("MERGE (q:Contribution {id:$id}) SET q.name=$name, q.status='pending', q.revision=1, q.label=$label, q.note=$note, q.author='demo-fixture', q.created_at='2026-12-01'",
                {"id": cid, "name": "Proposal: " + s["id"], "label": s["label"], "note": s["evidence_note"]})
            run("MATCH (q:Contribution {id:$q}), (s:Substitution {id:$s}) MERGE (q)-[:PROPOSES]->(s)", {"q": cid, "s": s["id"]})
    c.commit()
    counts = {r["l"]: r["n"] for r in c.execute("MATCH (n) RETURN labels(n)[0] AS l, count(*) AS n ORDER BY l").fetchall()}
    rels = c.execute("MATCH ()-[r]->() RETURN count(r) AS n").fetchall()[0]["n"]
    c.close()
    return {"nodes": counts, "relationships": rels}


if __name__ == "__main__":
    out = Path(sys.argv[1] if len(sys.argv) > 1 else ROOT / "data" / "store" / "foodgraph.rl")
    out.parent.mkdir(parents=True, exist_ok=True)
    print(json.dumps(seed(str(out)), indent=1))
