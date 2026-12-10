"""'What if a source were wrong?': walk back from a Source to the swaps it backs and the recipes that offer them. Read-only."""
from collections import defaultdict

from tests.test_api import session


def impact(c, src, tok=None):
    return c.get(f"/v1/sources/{src}/impact", headers={"X-Workspace": tok} if tok else {})


def test_the_ndsu_sheet_is_the_only_source_of_three_swaps(client):
    r = impact(client, "src_purdue_hhs784").json()
    lost = {s["id"] for s in r["swaps"] if s["loses_its_only_source"]}
    kept = {s["id"]: s["still_backed_by"] for s in r["swaps"] if not s["loses_its_only_source"]}
    assert lost == {"sub_milk_water_butter", "sub_sugar_brown", "sub_sugar_honey"}
    assert set(kept) == {"sub_butter_oil", "sub_flour_half_wholemeal"}
    assert all(any("California" in p for p in v) for v in kept.values())       # UC ANR backs both
    assert r["summary"] == {"swaps": 5, "would_lose_only_source": 3, "still_backed": 2,
                            "recipes_that_would_stop_offering_a_swap": ["Apple and oat muffins", "Banana muffins", "Fluffy pancakes", "Rice pudding",
                                                                        "Simple crêpes", "Tomato and onion soup", "Yogurt cake"]}
    honey = next(s for s in r["swaps"] if s["id"] == "sub_sugar_honey")
    assert honey["replaces"] == "White sugar" and honey["with"] == ["Honey"]
    assert "SUPPORTED_BY" in r["queries"][-1]["cypher"]                         # the real Cypher is shown


def test_every_egg_swap_survives_losing_one_egg_source(client):
    for src in ("src_ncsu_egg", "src_uaex_egg", "src_illinois_subs"):
        r = impact(client, src).json()
        assert r["swaps"] and r["summary"]["would_lose_only_source"] == 0, src


def test_offered_in_matches_what_each_recipe_page_offers(client):
    """The impact uses the same rule as the recipe page: the swap is documented for the recipe's or the line's dish kind."""
    offered = defaultdict(set)
    for rec in client.get("/v1/recipes").json()["recipes"]:
        calc = client.post(f"/v1/recipes/{rec['id']}/calculate", json={"servings": 4}).json()
        for opts in calc["substitution_options"].values():
            for s in opts:
                if s["valid_here"] and s["status"] == "approved":
                    offered[s["id"]].add(rec["title"])
    checked = 0
    for src in client.get("/v1/sources/impact").json()["sources"]:
        for s in impact(client, src["id"]).json()["swaps"]:
            assert set(s["offered_in"]) == offered[s["id"]], (src["id"], s["id"])
            checked += 1
    assert checked == 18                                                       # every approved swap-source link (the 2 pending ones are not counted)


def test_unknown_source_and_dataset_source(client):
    assert impact(client, "src_nope").status_code == 404
    off = impact(client, "src_off").json()                                     # a dataset backs products, not swaps
    assert off["swaps"] == [] and off["summary"]["would_lose_only_source"] == 0


def test_an_approved_suggestion_counts_in_the_reviewers_sandbox_only(client):
    before = impact(client, "src_illinois_subs").json()
    assert "con_demo_banana_pancake" not in {s["id"] for s in before["swaps"]}   # pending: not counted
    tok = session(client, "reviewer")
    pending = [x for x in client.get("/v1/contributions", headers={"X-Workspace": tok}).json()["contributions"] if x["substitution_id"] == "con_demo_banana_pancake"][0]
    ok = client.post(f"/v1/contributions/{pending['id']}/reviews", json={"decision": "approve", "rationale": "Checked against the sources for this test."}, headers={"X-Workspace": tok})
    assert ok.status_code == 200, ok.text
    after = impact(client, "src_illinois_subs", tok).json()
    assert "con_demo_banana_pancake" in {s["id"] for s in after["swaps"]}
    assert "con_demo_banana_pancake" not in {s["id"] for s in impact(client, "src_illinois_subs").json()["swaps"]}
