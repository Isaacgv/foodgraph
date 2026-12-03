"""The README's "Why a graph, not SQL joins": the Cypher and the SQL shown there give the same answer on the same facts."""
import re
import sqlite3
from pathlib import Path

import relate

ROOT = Path(__file__).resolve().parents[1]
README = (ROOT / "README.md").read_text(encoding="utf-8")
SECTION = README.split("## Why a graph, not SQL joins", 1)[1].split("\n## ", 1)[0]

TABLES = {   # table: (columns, Cypher that reads them from the graph)
    "recipe": ("id, title", "MATCH (r:Recipe) RETURN r.id, r.title"),
    "culinary_context": ("id, name", "MATCH (c:CulinaryContext) RETURN c.id, c.name"),
    "recipe_context": ("recipe_id, context_id", "MATCH (r:Recipe)-[:IN_CONTEXT]->(c:CulinaryContext) RETURN r.id, c.id"),
    "substitution": ("id, status", "MATCH (s:Substitution) RETURN s.id, s.status"),
    "substitution_context": ("substitution_id, context_id", "MATCH (s:Substitution)-[:VALID_FOR]->(c:CulinaryContext) RETURN s.id, c.id"),
    "ingredient_substitution": ("ingredient_id, substitution_id", "MATCH (i:Ingredient)-[:HAS_SUBSTITUTION]->(s:Substitution) RETURN i.id, s.id"),
    "replacement": ("substitution_id, ingredient_id, note, idx", "MATCH (s:Substitution)-[r:REPLACEMENT]->(j:Ingredient) RETURN s.id, j.id, r.note, r.idx"),
    "ingredient": ("id, name", "MATCH (i:Ingredient) RETURN i.id, i.name"),
}


def _block(lang: str) -> str:
    return re.search(rf"```{lang}\n(.*?)```", SECTION, re.S).group(1)


def test_cypher_and_sql_in_the_readme_agree():
    params = {"recipe": "rec_pancakes", "ing": "ing_egg"}
    conn = relate.connect(str(ROOT / "data/store/foodgraph.rl"), read_only=True)
    db = sqlite3.connect(":memory:")
    try:
        cur = conn.cursor()
        for table, (cols, q) in TABLES.items():
            cur.execute(q)
            rows = [tuple(r.values()) for r in cur.fetchall()]
            db.execute(f"CREATE TABLE {table} ({cols})")
            db.executemany(f"INSERT INTO {table} VALUES ({', '.join('?' * len(cols.split(',')))})", rows)
        cur.execute(_block("cypher"), params)
        graph = [tuple(r.values()) for r in cur.fetchall()]
    finally:
        conn.close()
    sql = db.execute(_block("sql"), params).fetchall()

    assert graph == sql
    assert len(graph) == 5 and {r[0] for r in graph} == {"sub_egg_flax", "sub_egg_oil_bakingpowder"}
    assert "sub_egg_banana" not in {r[0] for r in graph}                      # the README says banana is not among them
    assert f"same {['zero', 'one', 'two', 'three', 'four', 'five', 'six'][len(graph)]} rows" in SECTION
    assert SECTION.count("JOIN ") == 7                                        # the SQL shown really has 7 joins
