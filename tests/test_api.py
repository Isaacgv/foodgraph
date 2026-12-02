"""End-to-end through the API on a seeded graph: pantry search, calculation, documented-context rules, isolation, review, discovery."""
import json

import pytest

from backend.api import create_app
from backend.providers import ProviderError
from tests.conftest import make_client


def session(c, role="contributor"):
    tok = c.post("/v1/demo/session").json()["token"]
    return tok if role == "contributor" else c.post("/v1/demo/role", params={"role": role}, headers={"X-Workspace": tok}).json()["token"]


def line_id(c, recipe, ing):
    r = c.get(f"/v1/recipes/{recipe}").json()
    for lid, subs in r["substitution_options"].items():
        pass
    rec = c.get(f"/v1/recipes/{recipe}").json()
    return next(l for l in rec["lines"] if l["ingredient_id"] == ing), rec


def egg_line(c, recipe):
    # recipe lines are named <recipe>_<k>; find the egg line by looking at the substitution options keys
    r = c.get(f"/v1/recipes/{recipe}").json()
    for lid in r["substitution_options"]:
        if any(s["replacements"] and s["id"].startswith("sub_egg") for s in r["substitution_options"][lid]):
            return lid
    raise AssertionError("no egg line")


def test_health_and_stats(client):
    assert client.get("/health").json()["graph"] == "ok"
    s = client.get("/v1/stats").json()
    assert s["nodes"]["Recipe"] == 20 and s["nodes"]["Allergen"] == 14 and s["nodes"]["Product"] >= 90 and s["relationships"] > 2000


def test_pantry_search_ranks_and_explains(client):
    r = client.post("/v1/recipes/search", json={"pantry": [{"text": "flour"}, {"text": "milk"}, {"text": "bananas"}]}).json()
    assert r["results"][0]["coverage"] >= r["results"][-1]["coverage"]
    top = {x["id"]: x for x in r["results"]}
    assert "ing_flour_wheat" in r["pantry"] and top["rec_banana_porridge"]["missing"][0]["name"] == "Rolled oats"
    assert top["rec_banana_bread"]["could_substitute"][0]["use"] == ["Banana"]        # egg -> banana is documented for quick breads
    assert not top["rec_pancakes"]["could_substitute"]                                # ... but not for pancakes
    assert all("why" in x for x in r["results"]) and r["queries"]


def test_search_filters(client):
    veg = client.post("/v1/recipes/search", json={"pantry": [{"id": "ing_rice"}, {"id": "ing_milk_semi"}], "dietary": ["vegan"]}).json()
    assert [x["id"] for x in veg["results"]] == ["rec_tomato_rice"]                 # rice pudding has milk: not vegan; tomato rice is
    ok = client.post("/v1/recipes/search", json={"pantry": [{"id": "ing_pasta"}], "dietary": ["vegan"]}).json()
    assert {x["id"] for x in ok["results"]} == {"rec_spaghetti_tomato", "rec_garlic_pasta"}     # the cheese bake is not vegan
    nog = client.post("/v1/recipes/search", json={"pantry": [{"id": "ing_flour_wheat"}], "exclude_allergens": ["gluten"]}).json()
    assert nog["results"] == []
    unk = client.post("/v1/recipes/search", json={"pantry": [{"text": "dragonfruit"}]}).json()
    assert unk["unresolved"][0]["text"] == "dragonfruit" and unk["results"] == []


def test_scaling_keeps_per_serving_and_totals_scale(client):
    a = client.post("/v1/recipes/rec_pancakes/calculate", json={"servings": 2}).json()
    b = client.post("/v1/recipes/rec_pancakes/calculate", json={"servings": 4}).json()
    assert a["nutrition"]["per_serving"]["kcal"] == pytest.approx(b["nutrition"]["per_serving"]["kcal"], rel=1e-3)
    assert b["nutrition"]["total"]["kcal"] == pytest.approx(2 * a["nutrition"]["total"]["kcal"], rel=1e-3)
    assert b["cost"]["consumed_eur"] == pytest.approx(2 * a["cost"]["consumed_eur"], abs=0.02)
    assert a["cost"]["checkout_eur"] >= a["cost"]["consumed_eur"] and a["calculation_version"] and a["source_ids"]


def test_documented_context_rules(client):
    lid = egg_line(client, "rec_pancakes")
    bad = client.post("/v1/recipes/rec_pancakes/calculate", json={"servings": 4, "substitutions": {lid: "sub_egg_banana"}})
    assert bad.status_code == 422 and "other contexts" in bad.json()["detail"]
    good = client.post("/v1/recipes/rec_pancakes/calculate", json={"servings": 4, "substitutions": {lid: "sub_egg_flax"}}).json()
    names = {l["ingredient_id"]: l for l in good["lines"]}
    assert names["ing_flaxseed"]["substituted_for"] == "ing_egg" and names["ing_water"]["amount"] == pytest.approx(90)   # 2 eggs x 3 tbsp
    assert "ing_egg" not in names and good["baseline"] and good["highlight"]["nodes"]
    lid2 = egg_line(client, "rec_banana_bread")
    bb = client.post("/v1/recipes/rec_banana_bread/calculate", json={"servings": 8, "substitutions": {lid2: "sub_egg_banana"}}).json()
    assert bb["applied_substitutions"][0]["to"] == ["ing_banana"]
    assert "banana flavour" in json.dumps(bb["substitution_options"][lid2])        # trade-offs are returned with the option


def test_butter_oil_needs_melted_context(client):
    r = client.get("/v1/recipes/rec_rice_pudding").json()                           # butter not melted there
    opts = [s for subs in r["substitution_options"].values() for s in subs if s["id"] == "sub_butter_oil"]
    assert opts and opts[0]["valid_here"] is False
    r = client.get("/v1/recipes/rec_pancakes").json()
    assert any(s["id"] == "sub_butter_oil" and s["valid_here"] for subs in r["substitution_options"].values() for s in subs)


def test_recipe_with_unknown_ingredient_keeps_quantities_and_shows_coverage(seed_file):
    with make_client(seed_file, fake_fetch) as c:
        h = {"X-Workspace": session(c)}
        job = c.post("/v1/discoveries", json={"query": "avocado"}, headers=h).json()
        cand = [x for x in job["candidates"] if x["name"].startswith("Avocat, chair")][0]
        iid = c.post(f"/v1/discoveries/{job['id']}/confirm", json={"candidate_id": cand["candidate_id"], "idempotency_key": "avo-key-1"}, headers=h).json()["id"]
        d = c.post("/v1/recipes/drafts", json={"title": "Avocado toast", "servings": 2, "lines": [{"ingredient_id": iid, "amount": 150, "unit": "g"}, {"ingredient_id": "ing_flour_wheat", "amount": 100, "unit": "g"}, {"ingredient_id": "ing_oil_olive", "amount": 10, "unit": "ml"}]}, headers=h).json()
        r = c.post(f"/v1/recipes/{d['id']}/calculate", json={"servings": 4}, headers=h).json()
        assert next(l for l in r["lines"] if l["ingredient_id"] == iid)["amount"] == 300                # quantities retained and scaled
        assert r["cost"]["complete"] is False and any(l["status"] == "unknown" for l in r["cost"]["lines"])     # no price for the discovered food
        assert r["nutrition"]["complete"] is False or r["nutrition"]["coverage"]["kcal"]["lines_with_value"] == 3
        assert r["nutrition"]["total"]["kcal"] > 0
        assert c.get(f"/v1/recipes/{d['id']}").status_code == 404                                         # not visible without the workspace
        assert c.post("/v1/recipes/drafts", json={"title": "Bad", "servings": 1, "lines": [{"ingredient_id": "ing_nope", "amount": 1, "unit": "g"}]}, headers=h).status_code == 422


def test_product_detail_with_origin_unknown_and_allergen_warning(client):
    d = client.get("/v1/products/3450970120302").json()
    assert d["price"]["n"] >= 1 and d["allergens"]["warning"] and "origin" in d["origin_note"].lower()
    obs = d["observations"]
    assert len(obs) >= 3 and [o["date"] for o in obs] == sorted(o["date"] for o in obs) and d["history_note"]       # price history, oldest first
    assert client.get("/v1/products/0000000000000").status_code == 404


def test_graph_neighbourhood_is_bounded(client):
    g = client.get("/v1/graph/ing_egg", params={"limit": 10}).json()
    assert len(g["edges"]) <= 10 and g["nodes"][0]["id"] == "ing_egg"
    assert client.get("/v1/graph/nope").status_code == 404


def test_writes_need_a_session_and_workspaces_are_isolated(seed_file):
    with make_client(seed_file) as c:
        body = {"ingredient_id": "ing_milk_semi", "replacements": [{"ingredient_id": "ing_milk_oat", "volume_ratio": 1.0}], "context_ids": ["ctx_batter_baking"], "function": "liquid", "source_url": "https://example.org/x"}
        assert c.post("/v1/contributions", json=body).status_code == 422 or c.post("/v1/contributions", json=body).status_code == 401
        a, b = session(c), session(c)
        before = len(c.get("/v1/contributions", headers={"X-Workspace": b}).json()["contributions"])
        assert c.post("/v1/contributions", json=body, headers={"X-Workspace": a}).status_code == 200
        assert len(c.get("/v1/contributions", headers={"X-Workspace": a}).json()["contributions"]) == before + 1
        assert len(c.get("/v1/contributions", headers={"X-Workspace": b}).json()["contributions"]) == before    # B does not see A's write
        assert c.get("/v1/contributions", headers={"X-Workspace": "forged"}).status_code == 401
        assert c.post("/v1/demo/reset", headers={"X-Workspace": a}).status_code == 200
        assert len(c.get("/v1/contributions", headers={"X-Workspace": a}).json()["contributions"]) == before


def test_contribution_review_flow_updates_recommendations(seed_file):
    with make_client(seed_file) as c:
        author = session(c)
        reviewer = c.post("/v1/demo/role", params={"role": "reviewer"}, headers={"X-Workspace": author}).json()["token"]
        h_a, h_r = {"X-Workspace": author}, {"X-Workspace": reviewer}
        lid = egg_line(c, "rec_pancakes")
        # the seeded fixture proposes banana-for-egg in pancakes; pending proposals never enter the default calculation
        pend = [x for x in c.get("/v1/contributions", headers=h_a).json()["contributions"] if x["id"] == "contribution_demo_banana_pancake"][0]
        assert pend["status"] == "pending" and pend["sources"]
        assert c.post("/v1/recipes/rec_pancakes/calculate", json={"servings": 4, "substitutions": {lid: "sub_egg_banana_pancake"}}, headers=h_a).status_code == 422
        # a contributor cannot review; a reviewer must give a rationale
        assert c.post(f"/v1/contributions/{pend['id']}/reviews", json={"decision": "approve", "rationale": "looks fine to me"}, headers=h_a).status_code == 403
        assert c.post(f"/v1/contributions/{pend['id']}/reviews", json={"decision": "approve", "rationale": "x"}, headers=h_r).status_code == 422
        # own proposal cannot be self-approved (same user id)
        mine = c.post("/v1/contributions", json={"ingredient_id": "ing_egg", "replacements": [{"ingredient_id": "ing_apple_sauce", "ml_per_unit": 59}], "context_ids": ["ctx_pancake"], "function": "moisture", "source_url": "https://extension.illinois.edu/food/recipe-substitutions"}, headers=h_a).json()
        assert c.post(f"/v1/contributions/{mine['contribution_id']}/reviews", json={"decision": "approve", "rationale": "i wrote it myself"}, headers=h_a).status_code == 403
        # approve the seeded proposal as the reviewer: the graph changes in one transaction and the substitution becomes usable
        ok = c.post(f"/v1/contributions/{pend['id']}/reviews", json={"decision": "approve", "rationale": "Sources name cakes and muffins; accepted with the stated limitation."}, headers=h_r)
        assert ok.status_code == 200 and ok.json()["status"] == "approved"
        assert c.post(f"/v1/contributions/{pend['id']}/reviews", json={"decision": "reject", "rationale": "changed my mind"}, headers=h_r).status_code == 422   # already decided
        sub_id = pend["substitution_id"]
        calc = c.post("/v1/recipes/rec_pancakes/calculate", json={"servings": 4, "substitutions": {lid: sub_id}}, headers=h_a)
        assert calc.status_code == 200 and calc.json()["applied_substitutions"][0]["to"] == ["ing_banana"]
        # and it did not leak to the shared seed
        assert c.post("/v1/recipes/rec_pancakes/calculate", json={"servings": 4, "substitutions": {lid: sub_id}}).status_code == 422


def test_contribution_validation(seed_file):
    with make_client(seed_file) as c:
        h = {"X-Workspace": session(c)}
        base = {"ingredient_id": "ing_egg", "replacements": [{"ingredient_id": "ing_banana", "ml_per_unit": 59}], "context_ids": ["ctx_pancake"], "function": "moisture"}
        assert c.post("/v1/contributions", json={**base, "source_url": "javascript:alert(1)"}, headers=h).status_code == 422
        assert c.post("/v1/contributions", json={**base, "source_url": "http://insecure.example"}, headers=h).status_code == 422
        assert c.post("/v1/contributions", json={**base, "context_ids": ["nope"]}, headers=h).status_code == 422
        assert c.post("/v1/contributions", json={**base, "replacements": [{"ingredient_id": "ing_banana"}]}, headers=h).status_code == 422
        assert c.post("/v1/contributions", json={**base, "replacements": [{"ingredient_id": "ing_nope", "ml_per_unit": 5}]}, headers=h).status_code == 422


# ---- discovery (provider responses are labelled fixtures; live providers are checked by scripts/check_live.py) -------------------------
def fake_fetch(url, timeout=6.0, retries=1):
    if "wbsearchentities" in url:
        return {"search": [{"id": "Q961769"}]}
    if "wbgetentities" in url:
        return {"entities": {"Q961769": {"labels": {"fr": {"value": "avocat"}, "en": {"value": "avocado"}}, "descriptions": {"en": {"value": "fruit of the avocado tree"}}}}}
    raise ProviderError("unexpected " + url)


def down_fetch(url, timeout=6.0, retries=1):
    raise ProviderError("TimeoutError")


def test_discovery_unseen_ingredient_confirm_is_idempotent_and_usable(seed_file):
    with make_client(seed_file, fake_fetch) as c:
        h = {"X-Workspace": session(c)}
        assert c.get("/v1/ingredients", params={"q": "avocado"}).json()["found"] is False
        job = c.post("/v1/discoveries", json={"query": "avocado"}, headers=h).json()
        assert job["status"] == "candidates_found" and job["identity_evidence"][0]["external_id"] == "wikidata:Q961769"
        cand = [x for x in job["candidates"] if x["name"].startswith("Avocat, chair")][0]
        assert cand["provider"] == "ciqual" and cand["values"]["kcal"] > 100 and cand["source_id"] == "src_ciqual"
        key = "idem-key-1"
        r1 = c.post(f"/v1/discoveries/{job['id']}/confirm", json={"candidate_id": cand["candidate_id"], "idempotency_key": key}, headers=h).json()
        r2 = c.post(f"/v1/discoveries/{job['id']}/confirm", json={"candidate_id": cand["candidate_id"], "idempotency_key": key}, headers=h).json()
        assert r1 == r2 and r1["status"] == "pending_review"
        again = c.post("/v1/discoveries", json={"query": "avocado"}, headers=h).json()          # now it is local: no duplicate
        assert again["status"] in ("confirmed", "candidates_found")
        n = c.get("/v1/ingredients", headers=h).json()["ingredients"]
        assert sum(1 for i in n if i["id"] == r1["id"]) == 1
        # the shared seed is untouched and another workspace does not see it
        assert all(i["id"] != r1["id"] for i in c.get("/v1/ingredients").json()["ingredients"])
        assert c.post(f"/v1/discoveries/{job['id']}/confirm", json={"candidate_id": "cand_forged", "idempotency_key": "k-2222"}, headers=h).status_code == 422
        other = {"X-Workspace": session(c)}
        assert c.get(f"/v1/discoveries/{job['id']}", headers=other).status_code == 404


def test_discovery_outage_is_not_reported_as_no_match(seed_file):
    with make_client(seed_file, down_fetch) as c:
        h = {"X-Workspace": session(c)}
        job = c.post("/v1/discoveries", json={"query": "zzqx"}, headers=h).json()
        assert job["status"] == "failed" and any(p["status"] == "failed" for p in job["providers"]) and "NOT a confirmed no-match" in job["note"]
        p = c.post("/v1/discoveries", json={"query": "3017620422003", "entity_type": "product"}, headers=h).json()
        assert p["status"] == "failed"


def test_invented_ingredient_becomes_a_manual_draft_with_unknowns(seed_file):
    with make_client(seed_file, lambda *a, **k: {"search": []} if "wbsearch" in a[0] else {"entities": {}}) as c:
        h = {"X-Workspace": session(c)}
        job = c.post("/v1/discoveries", json={"query": "glorbleberry"}, headers=h).json()
        assert job["status"] == "no_match"
        d = c.post("/v1/ingredients/drafts", json={"name": "Glorbleberry", "category": "fruit"}, headers=h).json()
        assert d["status"] == "pending_review" and "nutrition" in d["unknown"]
        assert c.post("/v1/ingredients/drafts", json={"name": "Glorbleberry"}, headers=h).json()["id"] == d["id"]        # same draft, no duplicate
        r = c.post("/v1/recipes/search", json={"pantry": [{"id": d["id"]}]}, headers=h)
        assert r.status_code == 200
        assert c.post("/v1/ingredients/drafts", json={"name": "x"}, headers=h).status_code == 422


def test_off_barcode_discovery_with_fixture(seed_file):
    def fetch(url, timeout=6.0, retries=1):
        if "api/v2/product" in url:
            return {"status": 1, "product": {"product_name": "Fixture Oat Bar", "brands": "Acme", "quantity": "200 g", "product_quantity": 200, "product_quantity_unit": "g",
                                              "nutriments": {"energy-kcal_100g": 400, "proteins_100g": 8}, "allergens_tags": ["en:gluten"], "origins": ""}}
        if "prices" in url:
            return {"items": [{"id": 9001, "price": 1.99, "date": "2026-11-20", "price_is_discounted": False, "location": {"osm_address_country_code": "FR", "osm_name": "Shop", "osm_address_city": "Lyon"}},
                              {"id": 9002, "price": 2.5, "date": "2026-11-21", "location": {"osm_address_country_code": "DE", "osm_name": "Laden"}}]}
        raise ProviderError("unexpected")
    with make_client(seed_file, fetch) as c:
        h = {"X-Workspace": session(c)}
        job = c.post("/v1/discoveries", json={"query": "4000000000017", "entity_type": "product"}, headers=h).json()
        cand = job["candidates"][0]
        out = c.post(f"/v1/discoveries/{job['id']}/confirm", json={"candidate_id": cand["candidate_id"], "idempotency_key": "off-key-1", "ingredient_id": "ing_oats"}, headers=h).json()
        assert out["created"] == "product" and out["prices_added"] == 1                       # only the French price is kept
        d = c.get("/v1/products/4000000000017", headers=h).json()
        assert d["price"]["price"] == 1.99 and d["ingredient"]["id"] == "ing_oats"
        assert c.get("/v1/products/4000000000017").status_code == 404                          # not in the shared seed


# ---- food rules: allergens, lactose, colourings (unknown is not safe) --------------------------------------------------------------
def test_food_rules_exclude_products_and_flag_ingredients(client):
    base = client.post("/v1/recipes/rec_pancakes/calculate", json={"servings": 4}).json()
    milk_line = next(l for l in base["cost"]["lines"] if l["ingredient_id"] == "ing_milk_semi")
    assert milk_line["status"] == "priced"
    r = client.post("/v1/recipes/rec_pancakes/calculate", json={"servings": 4, "avoid": ["milk"]}).json()
    assert {c["ingredient_id"] for c in r["rule_conflicts"]} >= {"ing_milk_semi", "ing_butter"}           # the recipe itself contains milk
    milk = next(l for l in r["cost"]["lines"] if l["ingredient_id"] == "ing_milk_semi")
    assert milk["status"] == "priced" or "food rules" in milk["reason"]                                    # never silently picks a product that breaks a rule
    if milk["status"] == "priced":
        d = client.get(f"/v1/products/{milk['barcode']}").json()
        assert "milk" not in d["allergens"]["declared"] and d["allergens"]["label_data_present"]
    assert r["cost"]["consumed_eur"] >= base["cost"]["consumed_eur"] - 1e-9 or not r["cost"]["complete"]   # fewer products to choose from can only cost the same or more


def test_unknown_label_data_is_not_offered_when_a_rule_is_on():
    from backend.api import product_fits
    known = {"allergens_declared": True, "allergens": [], "traces": [], "additives": []}
    assert product_fits(known, ["gluten"]) and product_fits({**known, "allergens": ["milk"]}, ["gluten"])
    assert not product_fits({**known, "allergens": ["gluten"]}, ["gluten"])
    assert not product_fits({**known, "traces": ["nuts"]}, ["nuts"])                                       # "may contain" counts
    assert not product_fits({"allergens": [], "traces": []}, ["nuts"])                                     # no label data: not safe
    assert not product_fits({**known, "allergens": ["milk"]}, ["lactose"])
    assert not product_fits(known, ["milk"], {"allergens": ["milk"]})                                       # label forgot milk, but the ingredient is butter
    assert product_fits({**known, "allergens": ["milk"], "lactose_free_label": True}, ["lactose"])         # lactose-free milk drink
    assert not product_fits({**known, "additives": ["e100", "e330"]}, ["colourings"])
    assert product_fits({**known, "additives": ["e330"]}, ["colourings"])


def test_additives_and_lactose_free_label_on_product_page(client):
    rows = client.get("/v1/products", params={"q": "avoine"}).json()["products"] + client.get("/v1/products", params={"q": "alpro"}).json()["products"]
    flagged = [client.get(f"/v1/products/{p['barcode']}").json() for p in rows]
    assert any(d["labels"]["lactose_free"] for d in flagged)
    d = client.get("/v1/products/3450970120302").json()
    assert "additives_note" in d and isinstance(d["additives"], list)
