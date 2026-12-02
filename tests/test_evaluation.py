"""The quality evaluation is part of the test suite: if ranking, swap contexts, scaling or food rules regress, this fails."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "evaluation"))
import run_eval  # noqa: E402


def test_quality_evaluation_passes(client):
    r = run_eval.run(client)
    q = r["queries"]
    assert q["top1_correct"] == q["result_set_exact"] == q["order_exact"] == q["explanations_correct"] == q["n"]
    assert q["constraint_violations"] == 0 and q["swap_hints_found"] == q["swap_hints_expected"] > 0
    assert r["swap_context_rules"]["pairs_handled_correctly"] == r["swap_context_rules"]["recipe_line_x_swap_pairs"]
    assert r["swap_context_rules"]["invalid_swaps_wrongly_accepted"] == 0
    assert r["scaling"]["passed"] == r["scaling"]["checks"]
    assert r["food_rules"]["offered_products_that_break_the_rule"] == 0


def test_data_quality_report_has_no_hidden_gaps():
    import data_quality
    d = data_quality.main()
    assert d["ingredients"]["with_ciqual_profile"] == d["ingredients"]["total"]
    assert d["products"]["ingredients_with_no_priced_product"] == []
    assert d["swaps"]["each_with_at_least_one_source"] is True
    assert d["price_observations"]["total"] > 800
