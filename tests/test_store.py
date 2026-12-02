"""The persistent store committed to the repository (data/store/foodgraph.rl) must be the one the seed files produce, so it can never go stale."""
import shutil
from pathlib import Path

import relate

ROOT = Path(__file__).resolve().parent.parent
STORE = ROOT / "data" / "store" / "foodgraph.rl"


def counts(path: Path) -> tuple[dict, int]:
    conn = relate.connect(database=str(path), read_only=True)
    try:
        nodes = {r["l"]: r["n"] for r in conn.execute("MATCH (n) RETURN labels(n)[0] AS l, count(*) AS n ORDER BY l").fetchall()}
        rels = conn.execute("MATCH ()-[r]->() RETURN count(r) AS n").fetchall()[0]["n"]
        return nodes, rels
    finally:
        conn.close()


def test_committed_store_exists_and_has_the_documented_content(tmp_path):
    assert STORE.exists(), "run: python -m backend.graph.seed"
    copy = tmp_path / "copy.rl"
    shutil.copy(STORE, copy)                                  # one process per file: look at a copy
    nodes, rels = counts(copy)
    assert nodes["Recipe"] == 20 and nodes["Ingredient"] == 26 and nodes["Product"] == 98 and nodes["PriceObservation"] == 881 and nodes["Allergen"] == 14
    assert sum(nodes.values()) == 1497 and rels == 2643       # the numbers the README states


def test_committed_store_matches_a_fresh_seed(seed_file, tmp_path):
    copy = tmp_path / "copy.rl"
    shutil.copy(STORE, copy)
    assert counts(copy) == counts(seed_file), "the committed store is stale: rebuild it with `python -m backend.graph.seed`"
