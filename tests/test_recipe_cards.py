"""The home page's recipe cards: cost per serving and allergens, computed the same way as the recipe page."""


def test_cards_match_the_recipe_page(client):
    cards = {r["id"]: r for r in client.get("/v1/recipes", params={"details": "true"}).json()["recipes"]}
    assert len(cards) == 20
    for rid in ("rec_pancakes", "rec_banana_bread", "rec_garlic_pasta"):
        page = client.get(f"/v1/recipes/{rid}").json()
        c = cards[rid]
        assert c["contains_allergens"] == page["contains_allergens"] and c["dietary_labels"] == page["dietary_labels"]
        assert c["cost_per_serving_eur"] == round(page["cost"]["consumed_eur"] / page["servings"], 2) and c["cost_complete"] == page["cost"]["complete"], rid
    assert cards["rec_pancakes"]["cost_per_serving_eur"] == 0.29 and "milk" in cards["rec_pancakes"]["contains_allergens"]


def test_plain_list_stays_light(client):
    r = client.get("/v1/recipes").json()["recipes"][0]
    assert "cost_per_serving_eur" not in r and "contains_allergens" not in r
