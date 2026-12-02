"""Allergens are nodes the graph traverses, and the swaps added from the NDSU, UC and Illinois sources hold only where those sources say."""
import pytest

from backend.graph.seed import ALLERGENS
from tests.test_api import session

Q = lambda c, q, **p: c.post("/v1/cypher", json={"query": q, "params": p}).json()["rows"]


def test_allergen_relationships_match_the_label_data(client):
    ing = Q(client, "MATCH (i:Ingredient) OPTIONAL MATCH (i)-[:CONTAINS_ALLERGEN]->(a:Allergen) RETURN i.id AS id, i.allergens AS listed, collect(a.code) AS linked")
    assert all(sorted(r["listed"]) == sorted(r["linked"]) for r in ing)
    prod = Q(client, "MATCH (p:Product) OPTIONAL MATCH (p)-[:DECLARES_ALLERGEN]->(a:Allergen) RETURN p.barcode AS barcode, p.allergens AS listed, collect(a.code) AS linked")
    assert all(sorted(x for x in r["listed"] if x in ALLERGENS) == sorted(r["linked"]) for r in prod)
    assert sum(len(r["linked"]) for r in prod) > 30                               # the labels really are in the graph
    traces = Q(client, "MATCH (:Product)-[:MAY_CONTAIN]->(a:Allergen) RETURN count(*) AS n")[0]["n"]
    assert traces > 0


def test_what_shares_an_allergen_is_a_traversal(client):
    rows = Q(client, "MATCH (:Ingredient {id: 'ing_butter'})-[:CONTAINS_ALLERGEN]->(a:Allergen)<-[:CONTAINS_ALLERGEN]-(o:Ingredient) RETURN a.name AS allergen, collect(o.id) AS also")
    assert rows[0]["allergen"] == "Milk" and {"ing_milk_semi", "ing_yogurt", "ing_emmental"} <= set(rows[0]["also"])


def test_recipe_filter_uses_the_graph(client):
    r = client.post("/v1/recipes/search", json={"pantry": [{"text": "flour"}, {"text": "eggs"}, {"text": "oil"}], "exclude_allergens": ["lactose"]}).json()
    ids = {x["id"] for x in r["results"]}
    assert ids and not ids & {"rec_pancakes", "rec_crepes", "rec_banana_muffins", "rec_yogurt_cake", "rec_cheese_pasta_bake"}   # milk, butter or yogurt
    assert any("CONTAINS_ALLERGEN" in q["cypher"] for q in r["queries"])
    egg_free = client.post("/v1/recipes/search", json={"pantry": [{"text": "flour"}], "exclude_allergens": ["egg"]}).json()
    assert {x["id"] for x in egg_free["results"]} == {"rec_yogurt_flatbreads", "rec_cheese_pasta_bake"}



def options(c, recipe):
    r = c.get(f"/v1/recipes/{recipe}").json()
    return {s["id"]: (lid, s["valid_here"]) for lid, subs in r["substitution_options"].items() for s in subs}


def calc(c, recipe, lid, sub):
    return c.post(f"/v1/recipes/{recipe}/calculate", json={"servings": c.get(f"/v1/recipes/{recipe}").json()["servings"], "substitutions": {lid: sub}})


@pytest.mark.parametrize("recipe,sub,valid", [
    ("rec_pancakes", "sub_egg_oil_bakingpowder", True),       # Illinois "for leavening" + NC State names pancakes
    ("rec_cheese_omelette", "sub_egg_oil_bakingpowder", False), # shown as "not proven for this dish"
    ("rec_yogurt_cake", "sub_flour_half_wholemeal", True),
    ("rec_oat_cookies", "sub_flour_half_wholemeal", True),
    ("rec_yogurt_flatbreads", "sub_flour_half_wholemeal", False),
    ("rec_banana_muffins", "sub_milk_water_butter", True),     # "in baking"
    ("rec_pancakes", "sub_milk_water_butter", False),
    ("rec_rice_pudding", "sub_sugar_honey", True),             # not baked
    ("rec_yogurt_cake", "sub_sugar_honey", False),             # baked: NDSU's extra conditions are not applied, so not offered
])
def test_new_swaps_only_where_documented(client, recipe, sub, valid):
    opts = options(client, recipe)
    if valid is None:
        assert sub not in opts
        return
    lid, here = opts[sub]
    assert here is valid
    r = calc(client, recipe, lid, sub)
    assert r.status_code == (200 if valid else 422)


def test_half_wholemeal_keeps_the_flour_amount(client):
    lid, _ = options(client, "rec_yogurt_cake")["sub_flour_half_wholemeal"]
    r = calc(client, "rec_yogurt_cake", lid, "sub_flour_half_wholemeal").json()
    flour = {l["ingredient_id"]: l["grams"] for l in r["lines"] if l["ingredient_id"].startswith("ing_flour")}
    assert set(flour) == {"ing_flour_wheat", "ing_flour_wholemeal"}
    assert flour["ing_flour_wheat"] == pytest.approx(125, abs=1) and flour["ing_flour_wholemeal"] == pytest.approx(125 * 0.55 / 0.53, abs=2)   # same volume, denser flour
