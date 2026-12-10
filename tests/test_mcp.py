"""The MCP server over the real stdio protocol (a subprocess), exactly as VS Code or Claude Code would start it."""
import asyncio
import json
import sys
from pathlib import Path

import pytest

mcp = pytest.importorskip("mcp")
from mcp import ClientSession  # noqa: E402
from mcp.client.stdio import StdioServerParameters, stdio_client  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent


def run(coro):
    return asyncio.run(asyncio.wait_for(coro, 120))


async def with_session(fn, seed_file):
    params = StdioServerParameters(command=sys.executable, args=["-m", "backend.mcp_server"], cwd=str(ROOT), env={"FOODGRAPH_SEED": str(seed_file), "PATH": "/usr/bin:/bin"})
    async with stdio_client(params) as (r, w):
        async with ClientSession(r, w) as s:
            init = await s.initialize()

            async def call(name, **a):
                res = await s.call_tool(name, a)
                return res.structured_content or json.loads(res.content[0].text)
            return await fn(s, init, call)


def test_tools_are_listed_and_instructions_set_the_rules(seed_file):
    async def fn(s, init, call):
        names = {t.name for t in (await s.list_tools()).tools}
        assert {"search_recipes", "get_recipe", "product_info", "find_ingredient", "graph_neighborhood", "graph_stats", "list_recipes", "what_connects", "impact_of_source"} <= names
        assert "Answer ONLY from tool results" in init.instructions and "unknown" in init.instructions
        assert not any(n.startswith(("create", "approve", "write", "delete")) for n in names)       # read-only
    run(with_session(fn, seed_file))


def test_pantry_search_swaps_and_food_rules_through_mcp(seed_file):
    async def fn(s, init, call):
        r = await call("search_recipes", pantry=["flour", "milk", "bananas"])
        assert r["recipes"][0]["id"] == "rec_banana_porridge" and r["recipes"][0]["you_still_need"] == ["Rolled oats"]
        assert any("Egg -> Banana" in x for rec in r["recipes"] if rec["id"] == "rec_banana_bread" for x in rec["documented_swaps_that_fill_a_gap"])
        none = await call("search_recipes", pantry=["flour", "milk", "bananas"], avoid=["lactose"])
        assert none["recipes"] == [] and "lactose" in none["why_empty"]
        ok = await call("get_recipe", recipe_id="rec_pancakes", servings=2, swaps={"ing_egg": "sub_egg_flax"})
        assert {i["name"] for i in ok["ingredients"]} >= {"Flaxseed", "Water"} and ok["cost"]["prices_known"] == "7/7"
        assert any(o["swap_id"] == "sub_egg_banana" and o["works_here"] is False for o in ok["swap_options"]["ing_egg"]["options"])
        refused = await call("get_recipe", recipe_id="rec_pancakes", swaps={"ing_egg": "sub_egg_banana"})
        assert "documented for other contexts" in refused["error"]                                   # the same rule as the web app
        rule = await call("get_recipe", recipe_id="rec_pancakes", avoid=["lactose"])
        assert rule["conflicts_with_your_food_rules"] and "Semi-skimmed milk" in rule["cost"]["unknown_prices"]
        bad = await call("search_recipes", pantry=["flour"], avoid=["pineapple"])
        assert "unknown food rule" in bad["error"]
    run(with_session(fn, seed_file))


def test_product_and_graph_tools(seed_file):
    async def fn(s, init, call):
        p = await call("product_info", barcode_or_name="5411188115366")
        assert p["lactose_free_label"] is True and p["price"] and p["price_history"] and "unknown" in p["note"].lower()
        miss = await call("product_info", barcode_or_name="0000000000000")
        assert miss.get("error") or miss.get("found") is False
        g = await call("graph_neighborhood", node_id="sub_egg_flax")
        assert any("SUPPORTED_BY" in e for e in g["relationships"]) and any("VALID_FOR" in e for e in g["relationships"])
        w = await call("what_connects", a="rec_pancakes", b="allergen_milk")
        assert w["steps"] == 3 and any("contains the allergen Milk" in c for c in w["chains"])
        imp = await call("impact_of_source", source_id="src_purdue_hhs784")
        assert imp["would_lose_only_source"] == 3 and imp["still_backed"] == 2 and "Rice pudding" in imp["recipes_that_would_stop_offering_a_swap"]
        listed = await call("impact_of_source")
        assert {"src_purdue_hhs784", "src_ncsu_egg"} <= {x["id"] for x in listed["sources"]}
        unknown = await call("find_ingredient", query="dragonfruit")
        assert unknown["found"] is False
    run(with_session(fn, seed_file))
