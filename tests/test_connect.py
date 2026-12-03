"""'What connects them?': Relate's ALL SHORTEST between two things, through reviewed facts only."""
import pytest

from tests.test_api import session


def connect(c, a, b, tok=None):
    return c.get("/v1/graph/connect", params={"a": a, "b": b}, headers={"X-Workspace": tok} if tok else {})


def test_why_pancakes_are_not_milk_free(client):
    r = connect(client, "rec_pancakes", "allergen_milk").json()
    assert r["hops"] == 3 and r["from"]["name"] == "Fluffy pancakes" and r["to"]["label"] == "Allergen"
    texts = {p["text"] for p in r["paths"]}
    assert "Fluffy pancakes uses 300 ml of Semi-skimmed milk contains the allergen Milk" in texts
    assert any("Butter" in t for t in texts)
    assert "ALL SHORTEST" in r["queries"][-1]["cypher"]                       # the real Cypher is shown
    assert {n["labels"][0] for n in r["graph"]["nodes"]} == {"Recipe", "RecipeIngredient", "Ingredient", "Allergen"}


def test_a_product_by_barcode_reaches_a_recipe(client):
    r = connect(client, "3068110702235", "rec_banana_bread").json()
    assert r["paths"][0]["text"].startswith("Farine de blé T45 is a shop product for Wheat flour") and r["hops"] == 3


def test_a_pending_suggestion_connects_nothing_until_it_is_approved(client):
    before = connect(client, "ing_banana", "rec_pancakes").json()
    assert before["hops"] == 4                                                # not through the pending banana-for-pancakes proposal
    assert not any("con_demo_banana_pancake" in [s["id"] for s in p["steps"]] for p in before["paths"])

    tok = session(client, "reviewer")
    pending = [x for x in client.get("/v1/contributions", headers={"X-Workspace": tok}).json()["contributions"] if x["substitution_id"] == "con_demo_banana_pancake"][0]
    ok = client.post(f"/v1/contributions/{pending['id']}/reviews", json={"decision": "approve", "rationale": "Checked against the sources for this test."}, headers={"X-Workspace": tok})
    assert ok.status_code == 200, ok.text
    after = connect(client, "ing_banana", "rec_pancakes", tok).json()
    assert after["hops"] == 3 and any("con_demo_banana_pancake" in [s["id"] for s in p["steps"]] for p in after["paths"])
    assert connect(client, "ing_banana", "rec_pancakes").json()["hops"] == 4  # the shared graph is unchanged


def test_allergens_are_ends_not_shortcuts(client):
    r = connect(client, "rec_garlic_pasta", "allergen_egg").json()
    assert r["paths"] == [] and r["hops"] is None                             # no reviewed chain within 5 steps


@pytest.mark.parametrize("a,b,code", [("rec_pancakes", "nope", 404), ("rec_pancakes", "rec_pancakes", 422)])
def test_bad_requests(client, a, b, code):
    assert connect(client, a, b).status_code == code


def test_allergen_list(client):
    al = client.get("/v1/allergens").json()["allergens"]
    assert len(al) == 14 and {"id": "allergen_milk", "code": "milk", "name": "Milk"} in al
