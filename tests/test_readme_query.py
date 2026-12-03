"""The Relate CLI query in the README runs on the committed store and returns what the README says."""
import re
from pathlib import Path

import relate

ROOT = Path(__file__).resolve().parents[1]
README = (ROOT / "README.md").read_text(encoding="utf-8")


def _cli_block() -> str:
    m = re.search(r"relate query --database data/store/foodgraph\.rl .*?'\n```", README, re.S)
    assert m, "the Relate CLI example is missing from the README"
    return m.group(0)


def test_readme_cli_query_matches_the_listed_recipes():
    block = _cli_block()
    query = re.search(r"\\\n\s*'(MATCH.*?)'\n```", block, re.S).group(1)
    allergen = re.search(r"--param 'allergen=\"(\w+)\"'", block).group(1)
    listed = re.search(r"safe for a milk allergy: (.*?)\. The allergen", README).group(1)
    expected = re.findall(r"\*([^*]+)\*", listed)

    conn = relate.connect(str(ROOT / "data/store/foodgraph.rl"), read_only=True)
    try:
        cur = conn.cursor()
        cur.execute(query, {"allergen": allergen})
        got = [row["recipe"] for row in cur.fetchall()]
        cur.execute("MATCH (r:Recipe) RETURN count(r) AS n")
        total = cur.fetchall()[0]["n"]
    finally:
        conn.close()

    assert allergen == "milk"
    assert got == expected
    assert f"the {len(got)} of the {total} recipes" in README
