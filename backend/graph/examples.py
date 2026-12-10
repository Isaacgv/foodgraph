"""Ready-made, read-only Cypher examples. Shared by scripts/cypher.py, the in-app Cypher console and docs/using-relate.md;
tests/test_cypher_examples.py runs every one, so this list cannot go stale."""
from __future__ import annotations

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
    ("Which recipes are safe for a milk allergy? (a traversal through Allergen nodes; optional lines do not count)", {"allergen": "milk"},
     "MATCH (r:Recipe) WHERE NOT EXISTS { MATCH (r)-[:REQUIRES]->(ri:RecipeIngredient)-[:REFERS_TO]->(:Ingredient)-[:CONTAINS_ALLERGEN]->(:Allergen {code: $allergen}) "
     "WHERE coalesce(ri.optional, false) = false } RETURN r.title AS recipe ORDER BY recipe"),
    ("Which products declare the same allergen as an ingredient contains, and which only 'may contain' it?", {"ing": "ing_flour_wheat"},
     "MATCH (:Ingredient {id: $ing})-[:CONTAINS_ALLERGEN]->(a:Allergen)<-[rel:DECLARES_ALLERGEN|MAY_CONTAIN]-(p:Product) "
     "RETURN a.name AS allergen, type(rel) AS how, count(p) AS products, collect(p.name)[..4] AS examples ORDER BY allergen, how"),
    ("What connects two things? Every shortest path, through reviewed nodes only (the app's 'What connects them?')", {"a": "ing_banana", "b": "rec_pancakes"},
     "MATCH (a {id: $a}), (b {id: $b}) "
     "MATCH p = ALL SHORTEST (a)(()-[:REQUIRES|REFERS_TO|INSTANCE_OF|IN_CONTEXT|HAS_SUBSTITUTION|REPLACEMENT|VALID_FOR|CONTAINS_ALLERGEN]-"
     "(x WHERE x.status IS NULL OR x.status = 'approved')){1,5}(b) "
     "RETURN length(p) AS hops, [n IN nodes(p) | coalesce(n.title, n.name)] AS via"),
    ("What if a source were wrong? The swaps that would lose their only source, and the recipes that offer them", {"src": "src_purdue_hhs784"},
     "MATCH (src:Source {id: $src})<-[:SUPPORTED_BY]-(s:Substitution {status: 'approved'})<-[:HAS_SUBSTITUTION]-(i:Ingredient) "
     "WHERE NOT EXISTS { MATCH (s)-[:SUPPORTED_BY]->(o:Source) WHERE o <> src } "
     "OPTIONAL MATCH (r:Recipe)-[:REQUIRES]->(ri:RecipeIngredient)-[:REFERS_TO]->(i) "
     "WHERE EXISTS { MATCH (s)-[:VALID_FOR]->(c:CulinaryContext) WHERE EXISTS { (r)-[:IN_CONTEXT]->(c) } OR EXISTS { (ri)-[:IN_CONTEXT]->(c) } } "
     "RETURN s.id AS swap_without_another_source, i.name AS replaces, collect(DISTINCT r.title) AS recipes_that_offer_it ORDER BY swap_without_another_source"),
]
