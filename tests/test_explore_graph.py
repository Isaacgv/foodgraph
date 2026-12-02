"""Relate's own visualisation helper (relate.viz + neo4j-viz) renders a real query result from the committed store."""
import importlib.util
import subprocess
import sys
from pathlib import Path

import pytest

pytest.importorskip("neo4j_viz")
ROOT = Path(__file__).resolve().parent.parent


@pytest.mark.parametrize("view", ["swaps", "product", "recipe", "journey", "network", "overview"])
def test_views_render_standalone_html(view, tmp_path):
    out = tmp_path / f"{view}.html"
    r = subprocess.run([sys.executable, str(ROOT / "scripts" / "explore_graph.py"), "--view", view, "--out", str(out)], capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stderr
    html = out.read_text(encoding="utf-8")
    assert len(html) > 100_000 and "neo4j-viz" in html           # the standalone page with the graph embedded
    nodes = int(r.stdout.strip().splitlines()[-1].split(" nodes")[0])
    assert nodes >= 4
    if view == "overview":
        assert nodes > 100                                          # the whole knowledge core, not a toy slice


def test_the_picture_behind_the_refusal_is_in_the_graph():
    import shutil, tempfile, relate
    with tempfile.TemporaryDirectory() as t:
        shutil.copy(ROOT / "data/store/foodgraph.rl", Path(t) / "c.rl")
        c = relate.connect(database=str(Path(t) / "c.rl"), read_only=True)
        rows = c.execute("MATCH (s:Substitution {id: 'sub_egg_banana'})-[:VALID_FOR]->(x:CulinaryContext) RETURN x.id AS c").fetchall()
        assert [r["c"] for r in rows] == ["ctx_quick_bread"]


def test_big_mode_for_recordings(tmp_path):
    out = tmp_path / "big.html"
    r = subprocess.run([sys.executable, str(ROOT / "scripts" / "explore_graph.py"), "--view", "journey", "--big", "--height", "100vh", "--out", str(out)], capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stderr
    assert out.stat().st_size > 100_000
