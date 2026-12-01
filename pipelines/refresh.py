#!/usr/bin/env python
"""Feed the graph from its sources and publish it only if it is still good (a blue/green refresh).

  python pipelines/refresh.py                 # fetch fresh products and prices, build a CANDIDATE graph, test it, publish it
  python pipelines/refresh.py --offline       # rebuild from the CSVs already in data/processed (no network): the safe dry run
  python pipelines/refresh.py --target /srv/foodgraph/foodgraph.rl --refetch

Steps: back up data/processed -> (online) re-fetch Open Food Facts + Open Prices -> seed a candidate .rl -> gates (data quality + the
25-query evaluation) -> if every gate passes, atomically replace the live file and rewrite data/manifest.json; otherwise restore the
previous CSVs, delete the candidate and exit 1. A failed refresh never changes what users see.

It does not schedule itself: run it from cron or a systemd timer (see docs/bring-your-own-data.md). The API reads the graph at start, so
restart it after a successful refresh.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "evaluation"))
sys.path.insert(0, str(ROOT / "pipelines"))

PROCESSED = ROOT / "data" / "processed"


def gates(dq: dict, prev: dict | None, min_priced_pct: float, min_products: int) -> list[str]:
    """Return the reasons the candidate must NOT be published (empty = good)."""
    bad = []
    p = dq["products"]
    if p["total"] < min_products:
        bad.append(f"only {p['total']} products (minimum {min_products})")
    if p["total"] and 100 * p["with_french_price"] / p["total"] < min_priced_pct:
        bad.append(f"only {100 * p['with_french_price'] / p['total']:.0f}% of products have a French price (minimum {min_priced_pct:.0f}%)")
    if p["ingredients_with_no_priced_product"]:
        bad.append(f"ingredients with no priced product: {p['ingredients_with_no_priced_product']}")
    if dq["ingredients"]["with_ciqual_profile"] != dq["ingredients"]["total"]:
        bad.append("some ingredient has no CIQUAL profile")
    if dq["nutrient_coverage_pct"]["kcal"] < 100:
        bad.append("energy is missing for some ingredient")
    if not dq["swaps"]["each_with_at_least_one_source"]:
        bad.append("an approved swap has no source")
    if prev:                                         # regression against the previous good snapshot
        if p["total"] < 0.8 * prev["products"]["total"]:
            bad.append(f"products dropped from {prev['products']['total']} to {p['total']}")
        if dq["price_observations"]["total"] < 0.7 * prev["price_observations"]["total"]:
            bad.append("price observations dropped by more than 30%")
    return bad


def run(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--target", default=str(ROOT / "data" / "store" / "foodgraph.rl"), help="the live graph file to replace")
    ap.add_argument("--offline", action="store_true", help="do not fetch: rebuild from data/processed")
    ap.add_argument("--refetch", action="store_true", help="ignore the raw cache and ask the sources again")
    ap.add_argument("--min-priced-pct", type=float, default=85.0)
    ap.add_argument("--min-products", type=int, default=60)
    ap.add_argument("--no-eval", action="store_true", help="skip the 25-query evaluation gate (faster, less safe)")
    ap.add_argument("--no-manifest", action="store_true")
    a = ap.parse_args(argv)

    import data_quality
    from backend.graph.seed import seed

    target = Path(a.target)
    target.parent.mkdir(parents=True, exist_ok=True)
    prev_file = ROOT / "evaluation" / "data_quality.json"
    prev = json.loads(prev_file.read_text()) if prev_file.exists() else None
    backup = Path(tempfile.mkdtemp(prefix="foodgraph-refresh-"))
    shutil.copytree(PROCESSED, backup / "processed")
    cand = target.with_name(target.stem + ".candidate.rl")
    for f in target.parent.glob(cand.name + "*"):
        f.unlink(missing_ok=True)
    py = sys.executable

    def restore(why: str) -> int:
        shutil.rmtree(PROCESSED); shutil.copytree(backup / "processed", PROCESSED)
        for f in target.parent.glob(cand.name + "*"):
            f.unlink(missing_ok=True)
        if prev:
            prev_file.write_text(json.dumps(prev, indent=1, ensure_ascii=False))
        shutil.rmtree(backup, ignore_errors=True)
        print(f"NOT PUBLISHED: {why}\nThe live graph and data/processed are unchanged.")
        return 1

    try:
        if not a.offline:
            print("fetching products and prices (Open Food Facts, Open Prices)…")
            cmd = [py, str(ROOT / "pipelines" / "fetch_products.py")] + (["--refresh"] if a.refetch else [])
            if subprocess.run(cmd, cwd=ROOT).returncode:
                return restore("fetching failed (source down or rate-limited)")
        print("building the candidate graph…")
        stats = seed(str(cand))
        dq = data_quality.main()
        problems = gates(dq, prev, a.min_priced_pct, a.min_products)
        if problems:
            return restore("; ".join(problems))
        if not a.no_eval:
            import run_eval
            from fastapi.testclient import TestClient
            from backend.api import create_app
            print("running the 25-query evaluation on the candidate…")
            with TestClient(create_app(str(cand), tempfile.mkdtemp())) as c:
                r = run_eval.run(c)
            q = r["queries"]
            ok = (q["top1_correct"] == q["result_set_exact"] == q["order_exact"] == q["explanations_correct"] == q["n"] and q["constraint_violations"] == 0
                  and r["swap_context_rules"]["invalid_swaps_wrongly_accepted"] == 0 and r["scaling"]["passed"] == r["scaling"]["checks"]
                  and r["food_rules"]["offered_products_that_break_the_rule"] == 0)
            if not ok:
                return restore("the evaluation failed on the candidate (see evaluation/results.json)")
        os.replace(cand, target)                    # atomic on the same filesystem: readers see the old file or the new one
        for f in target.parent.glob(cand.name + "*"):
            f.unlink(missing_ok=True)
        if not a.no_manifest:
            import manifest
            manifest.main()
        shutil.rmtree(backup, ignore_errors=True)
        print(f"PUBLISHED {target} ({sum(stats['nodes'].values())} nodes, {stats['relationships']} relationships). Restart the API to load it.")
        return 0
    except Exception as exc:                        # any surprise must also leave the live graph untouched
        return restore(f"{type(exc).__name__}: {exc}")


if __name__ == "__main__":
    raise SystemExit(run())
