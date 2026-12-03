"""How fresh the data is, read from the graph and shown in the footer and by the MCP server."""
from backend.graph.adapter import GraphAdapter


def test_freshness_comes_from_the_graph(seed_file):
    a = GraphAdapter(str(seed_file), read_only=True)
    try:
        f = a.freshness()
        rows = a._rows("MATCH (o:PriceObservation) RETURN o.observed_at AS d")
    finally:
        a.close()
    dates = sorted(r["d"] for r in rows)
    assert f["fetched"] == max(d["retrieved"] for d in f["datasets"])
    assert {d["name"] for d in f["datasets"]} >= {"Open Food Facts", "Open Prices"}
    p = f["prices"]
    assert (p["total"], p["oldest"], p["newest"]) == (len(dates), dates[0], dates[-1])
    assert p["newest"] <= f["fetched"]                                        # no price from after the fetch
    assert p["since"] == f"{int(f['fetched'][:4]) - 1}{f['fetched'][4:]}"
    assert p["in_the_year_before_fetch"] == sum(d >= p["since"] for d in dates) > 0


def test_stats_carry_freshness(client):
    f = client.get("/v1/stats").json()["freshness"]
    assert f["fetched"] and f["prices"]["total"] > 0
