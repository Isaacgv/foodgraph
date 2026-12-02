#!/usr/bin/env python
"""Data-quality report: how complete and how fresh the seed data are. Reads the processed CSVs and the seed files (not the graph),
so it measures the DATA, independently of the application. Run: python evaluation/data_quality.py  -> evaluation/data_quality.json"""
from __future__ import annotations

import csv
import collections
import datetime
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TODAY = datetime.date(2026, 12, 1)             # retrieval date of the snapshot; ages are measured against it
NUTRIENTS = ["kcal", "protein_g", "carbs_g", "fat_g", "sugars_g", "fiber_g", "saturated_fat_g", "salt_g"]


def main() -> dict:
    P = list(csv.DictReader(open(ROOT / "data/processed/products.csv", encoding="utf-8")))
    O = list(csv.DictReader(open(ROOT / "data/processed/price_observations.csv", encoding="utf-8")))
    N = list(csv.DictReader(open(ROOT / "data/processed/nutrition.csv", encoding="utf-8")))
    ings = [i for i in json.loads((ROOT / "data/seed/ingredients.json").read_text())["ingredients"]]
    subs = json.loads((ROOT / "data/seed/substitutions.json").read_text())
    recipes = json.loads((ROOT / "data/seed/recipes.json").read_text())["recipes"]
    n_by_code = collections.Counter(o["barcode"] for o in O)
    newest = {}
    for o in O:
        newest[o["barcode"]] = max(newest.get(o["barcode"], "0000"), o["date"])
    ages = sorted((TODAY - datetime.date.fromisoformat(d)).days for d in newest.values())
    priced = [p for p in P if n_by_code[p["barcode"]] > 0]
    pct = lambda a, b: round(100 * a / b, 1) if b else None
    by_ing = collections.defaultdict(list)
    for p in P:
        by_ing[p["ingredient_id"]].append(p)
    used = {l["ing"] for r in recipes for l in r["ingredients"]}
    out = {
        "snapshot_date": TODAY.isoformat(),
        "ingredients": {"total": len(ings), "with_ciqual_profile": len(N), "used_in_recipes": len(used & {i["id"] for i in ings})},
        "nutrient_coverage_pct": {k: pct(sum(1 for n in N if n[k] != ""), len(N)) for k in NUTRIENTS},
        "nutrient_missing_examples": [f"{n['ingredient_id']}:{k} ({n[k + '_text'] or 'not available'})" for n in N for k in NUTRIENTS if n[k] == ""][:8],
        "products": {
            "total": len(P), "with_french_price": len(priced), "with_3plus_prices": sum(1 for p in P if n_by_code[p["barcode"]] >= 3),
            "unpriced": [f"{p['name'][:30]} ({p['ingredient_id']})" for p in P if n_by_code[p["barcode"]] == 0],
            "ingredients_with_no_priced_product": [i["id"] for i in ings if i["id"] != "ing_water" and not any(n_by_code[p["barcode"]] > 0 for p in by_ing[i["id"]])],
            "products_per_ingredient_min_max": [min(len(v) for v in by_ing.values()), max(len(v) for v in by_ing.values())],
        },
        "price_observations": {"total": len(O), "newest_age_days_median": ages[len(ages) // 2], "newest_age_days_p90": ages[int(len(ages) * 0.9) - 1],
                               "products_with_newest_price_within_180_days_pct": pct(sum(1 for a in ages if a <= 180), len(ages)),
                               "stores": len({(o["store"], o["city"]) for o in O}), "discounted_pct": pct(sum(1 for o in O if o["price_is_discounted"] == "True"), len(O))},
        "label_data": {"allergen_or_ingredient_data_pct": pct(sum(1 for p in P if p["allergens"] or p["ingredients_text"]), len(P)),
                       "declared_origin_pct": pct(sum(1 for p in P if p["origins"].strip()), len(P)),
                       "with_additives_listed_pct": pct(sum(1 for p in P if p["additives"]), len(P)),
                       "with_colourant_pct": pct(sum(1 for p in P if any(a[1:4].isdigit() and 100 <= int(a[1:4]) <= 199 for a in p["additives"].split(";") if a)), len(P)),
                       "lactose_free_label_pct": pct(sum(1 for p in P if "no-lactose" in p["labels"] or "lactose-free" in p["labels"]), len(P))},
        "label_vs_ciqual_energy": None,
        "swaps": {"approved": len(subs["substitutions"]), "each_with_at_least_one_source": all(s["sources"] for s in subs["substitutions"]),
                  "sources_per_swap": [len(s["sources"]) for s in subs["substitutions"]], "pending_fixtures": len(subs["contributions_fixture"])},
        "recipes": {"total": len(recipes), "ingredient_lines": sum(len(r["ingredients"]) for r in recipes)},
    }
    ciq = {n["ingredient_id"]: float(n["kcal"]) for n in N if n["kcal"] != ""}
    diffs = []
    for p in P:
        try:
            k = float(p["kcal_100"])
        except ValueError:
            continue
        ref = ciq.get(p["ingredient_id"])
        if ref and ref > 0:
            diffs.append(abs(k - ref) / ref)
    out["label_vs_ciqual_energy"] = {"products_compared": len(diffs), "differ_more_than_25pct": sum(1 for d in diffs if d > 0.25), "pct": pct(sum(1 for d in diffs if d > 0.25), len(diffs)),
                                      "note": "label energy (Open Food Facts) vs the generic CIQUAL profile of the same ingredient; both are shown to the user when they disagree"}
    (ROOT / "evaluation/data_quality.json").write_text(json.dumps(out, indent=1, ensure_ascii=False))
    return out


if __name__ == "__main__":
    print(json.dumps(main(), indent=1, ensure_ascii=False))
