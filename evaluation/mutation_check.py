"""Does the evaluation notice a broken app? Runs it twice with a deliberate breakage and writes evaluation/mutation.json.

    python evaluation/mutation_check.py      # then python evaluation/run_eval.py puts the numbers in docs/evaluation.md

1. The app's food-rule filter always says "fits": the evaluation must find offered products that break a rule (normally 0).
2. The expectations believe milk has no allergen: the lactose query must stop matching (normally all result sets are exact).
Nothing is written except mutation.json; the app and the seed files are untouched.
"""
from __future__ import annotations

import importlib.util
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient  # noqa: E402

import backend.api as api  # noqa: E402


def load_eval():
    spec = importlib.util.spec_from_file_location("run_eval", ROOT / "evaluation" / "run_eval.py")
    ev = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ev)
    return ev


def evaluate(ev) -> dict:
    with tempfile.TemporaryDirectory() as d:
        store = Path(d) / "foodgraph.rl"
        ev.seed(str(store))
        with TestClient(api.create_app(str(store), tempfile.mkdtemp())) as c:
            return ev.run(c)


def main() -> dict:
    ev = load_eval()
    original = api.product_fits
    api.product_fits = lambda *a, **k: True
    try:
        broken_filter = evaluate(ev)["food_rules"]["offered_products_that_break_the_rule"]
    finally:
        api.product_fits = original
    ev = load_eval()
    for ing in ev.ING.values():
        ing["allergens"] = [a for a in ing["allergens"] if a != "milk"]
    q = evaluate(ev)["queries"]
    out = {"filter_always_fits": {"offered_products_that_break_the_rule": broken_filter, "normally": 0, "caught": broken_filter > 0},
           "expectations_forget_milk": {"result_sets_exact": q["result_set_exact"], "of": q["n"], "caught": q["result_set_exact"] < q["n"]}}
    (ROOT / "evaluation" / "mutation.json").write_text(json.dumps(out, indent=1) + "\n")
    return out


if __name__ == "__main__":
    print(json.dumps(main(), indent=1))
