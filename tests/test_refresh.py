"""The refresh pipeline: a good candidate is published atomically, a bad one never touches the live file or the data."""
import hashlib
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipelines"))
sys.path.insert(0, str(ROOT / "evaluation"))
import refresh  # noqa: E402


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_offline_refresh_publishes_a_good_graph(tmp_path):
    target = tmp_path / "live.rl"
    assert refresh.run(["--offline", "--target", str(target), "--no-manifest"]) == 0
    assert target.exists() and not list(tmp_path.glob("*.candidate.rl*"))          # candidate renamed away, nothing left behind
    from fastapi.testclient import TestClient
    from backend.api import create_app
    with TestClient(create_app(str(target), str(tmp_path / "run"))) as c:
        assert c.get("/v1/stats").json()["nodes"]["Recipe"] == 20


def test_failed_gate_leaves_the_live_graph_and_data_untouched(tmp_path):
    target = tmp_path / "live.rl"
    target.write_bytes(b"previous good graph")
    before, csv_before = digest(target), digest(ROOT / "data/processed/products.csv")
    code = refresh.run(["--offline", "--target", str(target), "--no-manifest", "--min-products", "100000"])    # impossible bar
    assert code == 1
    assert digest(target) == before and digest(ROOT / "data/processed/products.csv") == csv_before
    assert not list(tmp_path.glob("*.candidate.rl*"))


def test_gates_catch_regressions():
    base = {"products": {"total": 98, "with_french_price": 94, "ingredients_with_no_priced_product": []}, "ingredients": {"total": 26, "with_ciqual_profile": 26},
            "nutrient_coverage_pct": {"kcal": 100.0}, "swaps": {"each_with_at_least_one_source": True}, "price_observations": {"total": 881}}
    assert refresh.gates(base, None, 85, 60) == []
    worse = {**base, "products": {"total": 40, "with_french_price": 20, "ingredients_with_no_priced_product": ["ing_egg"]}}
    msgs = " ".join(refresh.gates(worse, base, 85, 60))
    assert "only 40 products" in msgs and "no priced product" in msgs and "dropped" in msgs
    assert refresh.gates({**base, "swaps": {"each_with_at_least_one_source": False}}, None, 85, 60) == ["an approved swap has no source"]
