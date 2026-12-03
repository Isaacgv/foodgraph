"""Typo-tolerant ingredient search: a fallback that only suggests, never picks, and never turns an unknown food into a known one."""
import pytest

from backend.graph.adapter import GraphAdapter, fuzzy_terms


@pytest.fixture(scope="module")
def a(seed_file):
    g = GraphAdapter(str(seed_file), read_only=True)
    yield g
    g.close()


@pytest.mark.parametrize("typed,expected", [("bananna", "ing_banana"), ("yogourt", "ing_yogurt"), ("garlik", "ing_garlic"),
                                            ("onoin", "ing_onion"), ("honney", "ing_honey"), ("butterr", "ing_butter")])
def test_a_typo_is_suggested_as_close_spelling(a, typed, expected):
    m = a.resolve(typed)
    assert m[0]["id"] == expected and m[0]["match"] == "spelling"


@pytest.mark.parametrize("typed", ["salmon", "dragonfruit", "avocado", "quinoa", "tofu", "walnut", "peanuts", "hazelnut"])
def test_foods_we_do_not_have_stay_unknown(a, typed):
    assert a.resolve(typed) == []                                             # salmon~2 would have matched almond milk


def test_fuzzy_only_when_nothing_else_matched(a):
    assert {m["match"] for m in a.resolve("banana")} == {"exact"}
    assert "spelling" not in {m["match"] for m in a.resolve("farine")}


def test_fuzzy_terms():
    assert fuzzy_terms("bananna") == "bananna~1" and fuzzy_terms("spagetti") == "spagetti~2"
    assert fuzzy_terms("oil ollive") == "ollive~1" and fuzzy_terms("ab") == ""


def test_a_typo_is_never_added_to_the_pantry_by_itself(client):
    r = client.post("/v1/recipes/search", json={"pantry": [{"text": "bananna"}, {"text": "flour"}]}).json()
    assert r["unresolved"][0]["text"] == "bananna" and r["unresolved"][0]["candidates"][0]["match"] == "spelling"
    m = client.get("/v1/ingredients", params={"q": "yogourt"}).json()
    assert m["matches"][0]["id"] == "ing_yogurt" and m["matches"][0]["match"] == "spelling"
