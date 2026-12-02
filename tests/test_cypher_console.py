"""The in-app Cypher console: your own queries, bounded, and never able to change the graph."""
import pytest

from tests.test_api import session


def ask(c, query, tok=None, **params):
    return c.post("/v1/cypher", json={"query": query, "params": params}, headers={"X-Workspace": tok} if tok else {})


def recipes(c, tok=None):
    return ask(c, "MATCH (r:Recipe) RETURN count(r) AS n", tok).json()["rows"][0]["n"]


def test_examples_are_served_and_run(client):
    ex = client.get("/v1/cypher/examples").json()["examples"]
    assert len(ex) >= 15
    for e in ex:
        r = client.post("/v1/cypher", json={"query": e["query"], "params": e["params"]})
        assert r.status_code == 200 and r.json()["rows"], e["title"]


def test_parameters_columns_and_the_context_rule(client):
    r = ask(client, "MATCH (r:Recipe {id: $recipe})-[:IN_CONTEXT]->(c:CulinaryContext)<-[:VALID_FOR]-(s:Substitution {status: 'approved'})"
                    "<-[:HAS_SUBSTITUTION]-(:Ingredient {id: $ing}) RETURN DISTINCT s.id AS swap", recipe="rec_pancakes", ing="ing_egg").json()
    assert r["columns"] == ["swap"] and {x["swap"] for x in r["rows"]} == {"sub_egg_flax", "sub_egg_oil_bakingpowder"} and r["graph_of"] == "the shared reference graph"


def test_nodes_and_relationships_come_back_as_a_graph(client):
    r = ask(client, "MATCH (r:Recipe {id: 'rec_pancakes'})-[x:IN_CONTEXT]->(c) RETURN r, x, c").json()
    g = r["graph"]
    assert {n["labels"][0] for n in g["nodes"]} == {"Recipe", "CulinaryContext"} and g["edges"][0]["type"] == "IN_CONTEXT"
    assert r["rows"][0]["r"]["props"]["title"] == "Fluffy pancakes"


@pytest.mark.parametrize("q", [
    "MATCH (r:Recipe) DETACH DELETE r",
    "CREATE (:Recipe {id: 'x'})",
    "MATCH (r:Recipe) SET r.title = 'hacked' RETURN r",
    "merge (n:Ingredient {id: 'ing_x'}) return n",
    "MATCH (n) RETURN n LIMIT 1; MATCH (r:Recipe) DELETE r",
    "DROP INDEX ingredient_search",
])
def test_writes_are_refused_on_the_seed_and_on_a_sandbox(client, q):
    tok = session(client)
    for t in (None, tok):
        before = recipes(client, t)
        r = ask(client, q, t)
        assert r.status_code == 422 and ("read-only" in r.json()["detail"] or "one statement" in r.json()["detail"])
        assert recipes(client, t) == before == 20


def test_words_inside_strings_are_not_clauses(client):
    r = ask(client, "RETURN 'CREATE, SET and DELETE are just words here' AS text")
    assert r.status_code == 200 and r.json()["rows"][0]["text"].startswith("CREATE")


def test_sandbox_sees_its_own_changes(client):
    tok = session(client)
    q = "MATCH (q:Contribution) RETURN count(q) AS n"
    before = ask(client, q, tok).json()
    assert before["graph_of"] == "your sandbox"
    body = {"ingredient_id": "ing_milk_semi", "replacements": [{"ingredient_id": "ing_milk_oat", "volume_ratio": 1.0}],
            "context_ids": ["ctx_batter_baking"], "function": "liquid", "source_url": "https://example.org/x"}
    assert client.post("/v1/contributions", json=body, headers={"X-Workspace": tok}).status_code == 200
    assert ask(client, q, tok).json()["rows"][0]["n"] == before["rows"][0]["n"] + 1          # your suggestion is in your graph
    assert ask(client, q).json()["rows"][0]["n"] == before["rows"][0]["n"]                     # ... and not in the shared one


def test_rows_are_capped_and_slow_queries_stopped(client):
    r = ask(client, "MATCH (n) RETURN n.id AS id").json()
    assert len(r["rows"]) == r["limits"]["max_rows"] and r["truncated"]
    slow = ask(client, "MATCH (a), (b), (c) RETURN count(*) AS n")
    assert slow.status_code == 422 and "stopped after" in slow.json()["detail"]
    assert ask(client, "RETURN 1 AS ok").json()["rows"] == [{"ok": 1}]          # the connection is still usable


def test_syntax_errors_are_explained(client):
    r = ask(client, "MATCH (n RETURN n")
    assert r.status_code == 422 and r.json()["detail"]
