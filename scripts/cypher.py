"""Explore a FoodGraph Relate store with read-only Cypher, without the web app.

    python scripts/cypher.py --examples                 # list the ready-made queries
    python scripts/cypher.py --example 4                # run one
    python scripts/cypher.py "MATCH (i:Ingredient) RETURN i.id AS id, i.name AS name ORDER BY name"
    python scripts/cypher.py --param ing=ing_egg "MATCH (i:Ingredient {id: $ing})-[:HAS_SUBSTITUTION]->(s) RETURN s.id AS swap, s.status AS status"

The store defaults to data/store/foodgraph.rl (build it with `python -m backend.graph.seed data/store/foodgraph.rl`). It is copied to a temporary
file first, because Relate allows one process per .rl file and the API may have it open; the copy is opened READ-ONLY, so nothing here can
change your data. tests/test_cypher_examples.py runs every example, so this list cannot go stale.
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
import tempfile
from pathlib import Path

import relate

ROOT = Path(__file__).resolve().parent.parent

sys.path.insert(0, str(ROOT))                                  # works without installing the package too
from backend.graph.examples import EXAMPLES  # noqa: E402  (title, parameters, cypher)


def resolve(store: str | None) -> Path:
    p = Path(store) if store else ROOT / "data" / "store" / "foodgraph.rl"
    if not p.exists():
        sys.exit(f"Store not found: {p}. Build it first:\n  python -m backend.graph.seed data/store/foodgraph.rl")
    return p


def run(cypher: str, params: dict | None = None, store: str | None = None) -> list[dict]:
    with tempfile.TemporaryDirectory() as tmp:
        copy = Path(tmp) / "copy.rl"
        shutil.copy(resolve(store), copy)
        conn = relate.connect(database=str(copy), read_only=True)
        try:
            return [dict(r) for r in conn.execute(cypher, params or {}).fetchall()]
        finally:
            conn.close()


def show(rows: list[dict], limit: int) -> None:
    if not rows:
        print("(no rows)")
        return
    cols = list(rows[0])
    cell = lambda v: json.dumps(v, ensure_ascii=False) if isinstance(v, (list, dict)) else str(v)
    shown = rows[:limit]
    widths = [min(60, max(len(c), *(len(cell(r[c])) for r in shown))) for c in cols]
    line = lambda vals: "  ".join(v[:w].ljust(w) for v, w in zip(vals, widths))
    print(line(cols)); print(line(["-" * w for w in widths]))
    for r in shown:
        print(line([cell(r[c]) for c in cols]))
    print(f"({len(rows)} row{'s' if len(rows) != 1 else ''}{'' if len(rows) <= limit else f', showing {limit}'})")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("query", nargs="?", help="Cypher query (read-only)")
    ap.add_argument("--store", help="path to a .rl file (default data/store/foodgraph.rl)")
    ap.add_argument("--param", action="append", default=[], metavar="KEY=VALUE", help="query parameter, repeatable")
    ap.add_argument("--limit", type=int, default=40)
    ap.add_argument("--examples", action="store_true", help="list the ready-made queries")
    ap.add_argument("--example", type=int, metavar="N", help="run ready-made query number N")
    a = ap.parse_args()
    if a.examples:
        for i, (title, params, cy) in enumerate(EXAMPLES, 1):
            print(f"{i:>2}. {title}\n    {cy}" + (f"\n    params: {params}" if params else ""))
        return
    if a.example:
        title, params, cy = EXAMPLES[a.example - 1]
        print(f"# {title}\n# params: {params}\n{cy}\n")
        show(run(cy, params, a.store), a.limit)
        return
    if not a.query:
        ap.error("give a query, or use --examples / --example N")
    show(run(a.query, dict(p.split("=", 1) for p in a.param), a.store), a.limit)


if __name__ == "__main__":
    main()
