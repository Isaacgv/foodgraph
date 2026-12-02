#!/usr/bin/env python
"""Quality evaluation of recommendations, swaps, scaling and food rules.

Expectations are derived INDEPENDENTLY of the engine, from the seed files (recipes.json, ingredients.json, substitutions.json), with plain
set logic: the engine ranks with Cypher; this script re-derives the answer by hand. A pass means the software follows its documented
rules, NOT that a recipe is good cooking or a swap is good science (there is no gold standard for that).

  python evaluation/run_eval.py     -> evaluation/results.json and docs/evaluation.md
"""
from __future__ import annotations

import json
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from fastapi.testclient import TestClient  # noqa: E402

from backend.api import create_app, product_fits, RULES  # noqa: E402
from backend.graph.seed import seed  # noqa: E402

SEEDS = ROOT / "data" / "seed"
ING = {i["id"]: i for i in json.loads((SEEDS / "ingredients.json").read_text())["ingredients"]}
REC = json.loads((SEEDS / "recipes.json").read_text())["recipes"]
SUBS = json.loads((SEEDS / "substitutions.json").read_text())["substitutions"]
STAPLES = {"ing_salt", "ing_water"}

# 25 representative pantry queries: what a home cook would plausibly type, with the filters the UI offers
Q = [
    ("flour, milk, banana", ["ing_flour_wheat", "ing_milk_semi", "ing_banana"], {}),
    ("pasta and tomatoes", ["ing_pasta", "ing_tomato_canned"], {}),
    ("eggs, milk, cheese", ["ing_egg", "ing_milk_semi", "ing_emmental"], {}),
    ("rice, milk, sugar", ["ing_rice", "ing_milk_semi", "ing_sugar"], {}),
    ("oats, milk, banana, honey", ["ing_oats", "ing_milk_semi", "ing_banana", "ing_honey"], {}),
    ("everything for pancakes", ["ing_flour_wheat", "ing_milk_semi", "ing_egg", "ing_butter", "ing_sugar", "ing_baking_powder"], {}),
    ("everything for banana bread", ["ing_flour_wheat", "ing_banana", "ing_egg", "ing_butter", "ing_sugar_brown", "ing_baking_powder"], {}),
    ("only an egg", ["ing_egg"], {}),
    ("only a banana", ["ing_banana"], {}),
    ("only an onion", ["ing_onion"], {}),
    ("only oats", ["ing_oats"], {}),
    ("flour and milk, no staples assumed", ["ing_flour_wheat", "ing_milk_semi"], {"assume_staples": False}),
    ("flour, milk, banana, vegan", ["ing_flour_wheat", "ing_milk_semi", "ing_banana"], {"dietary": ["vegan"]}),
    ("pasta, tomatoes, vegan", ["ing_pasta", "ing_tomato_canned"], {"dietary": ["vegan"]}),
    ("flour, milk, egg, no gluten", ["ing_flour_wheat", "ing_milk_semi", "ing_egg"], {"exclude_allergens": ["gluten"]}),
    ("egg, milk, cheese, no egg", ["ing_egg", "ing_milk_semi", "ing_emmental"], {"exclude_allergens": ["egg"]}),
    ("rice, milk, sugar, under 30 min", ["ing_rice", "ing_milk_semi", "ing_sugar"], {"max_minutes": 30}),
    ("flour, milk, egg, under 20 min", ["ing_flour_wheat", "ing_milk_semi", "ing_egg"], {"max_minutes": 20}),
    ("flour, milk, banana, no lactose", ["ing_flour_wheat", "ing_milk_semi", "ing_banana"], {"exclude_allergens": ["lactose"]}),
    ("pasta night", ["ing_pasta", "ing_tomato_canned", "ing_garlic", "ing_onion", "ing_oil_olive"], {}),
    ("flour, milk, egg, sugar, under 0.30 EUR", ["ing_flour_wheat", "ing_milk_semi", "ing_egg", "ing_sugar"], {"max_cost_per_serving": 0.30}),
    ("banana, oats, honey, vegetarian", ["ing_banana", "ing_oats", "ing_honey"], {"dietary": ["vegetarian"]}),
    ("only rice", ["ing_rice"], {}),
    ("only salt (a staple)", ["ing_salt"], {}),
    ("flour, milk, banana + a food the graph does not know", ["ing_flour_wheat", "ing_milk_semi", "ing_banana"], {"_unknown": "dragonfruit"}),
]


def expected(pantry: list[str], f: dict) -> list[dict]:
    """Hand-derived ranking: coverage desc, fewer missing, title asc; staples alone never count; filters by ingredient attributes."""
    pset = set(pantry) | (STAPLES if f.get("assume_staples", True) else set())
    out = []
    for r in REC:
        req = {l["ing"] for l in r["ingredients"] if not l.get("optional")}
        matched = req & pset
        if not (matched - STAPLES):
            continue
        lines = [ING[l["ing"]] for l in r["ingredients"] if not l.get("optional")]
        allergens = {a for i in lines for a in i["allergens"]}
        if f.get("max_minutes") and r["minutes"] > f["max_minutes"]:
            continue
        diets = f.get("dietary", [])
        if "vegan" in diets and not all("vegan" in i["dietary"] for i in lines):
            continue
        if "vegetarian" in diets and not all(set(i["dietary"]) & {"vegetarian", "vegan"} for i in lines):
            continue
        if any(a in allergens or (a == "lactose" and "milk" in allergens) for a in f.get("exclude_allergens", [])):
            continue
        out.append({"id": r["id"], "coverage": len(matched) / len(req), "missing": sorted(req - pset), "matched": sorted(matched), "title": r["title"], "ctx": set(r["contexts"]) | {c for l in r["ingredients"] for c in l.get("contexts", [])}})
    out.sort(key=lambda x: (-x["coverage"], len(x["missing"]), x["title"]))
    return out


def main() -> dict:
    with tempfile.TemporaryDirectory() as d:
        seed_file = Path(d) / "foodgraph.rl"
        seed(str(seed_file))
        with TestClient(create_app(str(seed_file), tempfile.mkdtemp())) as c:
            res = run(c)
    (ROOT / "evaluation/results.json").write_text(json.dumps(res, indent=1, ensure_ascii=False))
    write_doc(res)
    return res


def run(c) -> dict:
    names = {i: v["name"] for i, v in ING.items()}
    cases, set_ok, order_ok, top1_ok, viol, expl_ok, sub_hint_ok, sub_hint_n, unres_ok, lat = [], 0, 0, 0, 0, 0, 0, 0, 0, []
    n_top1 = 0
    for label, pantry, f in Q:
        body = {"pantry": [{"id": i} for i in pantry] + ([{"text": f["_unknown"]}] if f.get("_unknown") else []), **{k: v for k, v in f.items() if not k.startswith("_")}}
        t = time.perf_counter(); r = c.post("/v1/recipes/search", json=body).json(); lat.append((time.perf_counter() - t) * 1000)
        exp = expected(pantry, f)
        got = r["results"]
        got_ids = [g["id"] for g in got]
        if f.get("max_cost_per_serving"):
            # no independent price source: re-derive the cap from the same search WITHOUT the cap (a recipe is dropped iff its known cost exceeds it)
            cap = f["max_cost_per_serving"]
            free = c.post("/v1/recipes/search", json={**{k: v for k, v in body.items() if k != "max_cost_per_serving"}}).json()["results"]
            want_ids = [g["id"] for g in free if g["cost_per_serving_eur"] is None or g["cost_per_serving_eur"] <= cap]
            ok_set = set(got_ids) == set(want_ids) and set(want_ids) <= {e["id"] for e in exp}
            ok_order = got_ids == want_ids
            exp = [e for e in exp if e["id"] in want_ids]
        else:
            ok_set = set(got_ids) == {e["id"] for e in exp}
            ok_order = got_ids == [e["id"] for e in exp]
        top1 = (not exp and not got) or (bool(got) and bool(exp) and got[0]["id"] == exp[0]["id"] and abs(got[0]["coverage"] - round(exp[0]["coverage"], 2)) < 0.011)
        set_ok += ok_set; order_ok += ok_order; top1_ok += top1; n_top1 += 1
        # constraint violations: any returned recipe that breaks a filter by the independent rule
        allowed = {e["id"] for e in expected(pantry, {k: v for k, v in f.items() if k != "max_cost_per_serving"})}
        v = [g["id"] for g in got if g["id"] not in allowed]
        viol += len(v)
        # explanation correctness: matched / missing names equal the hand-derived ones
        e_by = {e["id"]: e for e in exp}
        ex = all(g["id"] in e_by and sorted(m["id"] for m in g["missing"]) == e_by[g["id"]]["missing"] and sorted(g["matched"]) == sorted(names[i] for i in e_by[g["id"]]["matched"]) for g in got)
        expl_ok += ex
        # documented-swap hints: independent derivation
        subs_ok = True
        for g in got:
            want = set()
            for m in e_by.get(g["id"], {"missing": []})["missing"]:
                for s in SUBS:
                    if s["ingredient"] == m and set(s["contexts"]) & e_by[g["id"]]["ctx"] and all(rp["ing"] in (set(pantry) | (STAPLES if f.get("assume_staples", True) else set())) for rp in s["replacements"]):
                        want.add(s["id"])
            have = {x["substitution_id"] for x in g["could_substitute"]}
            sub_hint_n += len(want); sub_hint_ok += len(want & have)
            subs_ok &= want == have
        ex &= subs_ok
        if f.get("_unknown"):
            unres_ok += bool(r["unresolved"]) and r["unresolved"][0]["text"] == f["_unknown"]
        cases.append({"query": label, "returned": got_ids, "expected": [e["id"] for e in exp], "set_exact": ok_set, "order_exact": ok_order, "top1": bool(top1), "violations": v, "explanation_correct": bool(ex)})
    # --- swaps: context rules over every (recipe line, approved swap)
    pairs = ok_pairs = bad_accept = bad_reject = 0
    for r in REC:
        det = c.get(f"/v1/recipes/{r['id']}").json()
        ctxs = set(r["contexts"])
        for k, l in enumerate(r["ingredients"]):
            lid = f"{r['id']}_{k}"
            for s in SUBS:
                if s["ingredient"] != l["ing"]:
                    continue
                pairs += 1
                valid = bool((ctxs | set(l.get("contexts", []))) & set(s["contexts"]))
                shown = next((o for o in det["substitution_options"].get(lid, []) if o["id"] == s["id"]), None)
                resp = c.post(f"/v1/recipes/{r['id']}/calculate", json={"servings": r["servings"], "substitutions": {lid: s["id"]}})
                ok = shown is not None and shown["valid_here"] == valid and (resp.status_code == 200) == valid
                ok_pairs += ok
                bad_accept += (resp.status_code == 200 and not valid); bad_reject += (resp.status_code != 200 and valid)
    # --- scaling invariants over every recipe
    scal_n = scal_ok = 0
    for r in REC:
        base = c.post(f"/v1/recipes/{r['id']}/calculate", json={"servings": 1}).json()
        for sv in (2, 3, 6, 10):
            x = c.post(f"/v1/recipes/{r['id']}/calculate", json={"servings": sv}).json()
            scal_n += 1
            per = abs(x["nutrition"]["per_serving"]["kcal"] - base["nutrition"]["per_serving"]["kcal"]) <= max(0.5, 0.002 * base["nutrition"]["per_serving"]["kcal"])
            tot = abs(x["nutrition"]["total"]["kcal"] - sv * base["nutrition"]["total"]["kcal"]) <= max(0.5, 0.002 * sv * base["nutrition"]["total"]["kcal"])
            cost = abs(x["cost"]["consumed_eur"] - sv * base["cost"]["consumed_eur"]) <= 0.02 * sv
            scal_ok += per and tot and cost
    # --- food rules: no priced product offered may break a rule; count how many lines become unknown
    rule_lines = rule_viol = rule_unknown = 0
    for rule in sorted(RULES):
        for r in REC:
            x = c.post(f"/v1/recipes/{r['id']}/calculate", json={"servings": r["servings"], "avoid": [rule]}).json()
            for l in x["cost"]["lines"]:
                rule_lines += 1
                if l["status"] == "unknown":
                    rule_unknown += 1
                elif l["status"] == "priced":
                    d = c.get(f"/v1/products/{l['barcode']}").json()
                    p = {**d["product"], "allergens": d["allergens"]["declared"], "traces": d["allergens"]["traces"], "allergens_declared": d["allergens"]["label_data_present"],
                         "additives": [a["code"].lower() for a in d["additives"]], "lactose_free_label": d["labels"]["lactose_free"], "colourings_free_label": d["labels"]["colourings_free"]}
                    ing = ING[l["ingredient_id"]]
                    rule_viol += not product_fits(p, [rule], ing)
    lat.sort()
    n = len(Q)
    return {
        "queries": {"n": n, "top1_correct": top1_ok, "result_set_exact": set_ok, "order_exact": order_ok, "constraint_violations": viol, "explanations_correct": expl_ok,
                    "swap_hints_expected": sub_hint_n, "swap_hints_found": sub_hint_ok, "unknown_food_listed_as_unresolved": unres_ok, "latency_ms_p50": round(lat[n // 2], 1), "latency_ms_p95": round(lat[int(n * .95) - 1], 1)},
        "swap_context_rules": {"recipe_line_x_swap_pairs": pairs, "pairs_handled_correctly": ok_pairs, "invalid_swaps_wrongly_accepted": bad_accept, "valid_swaps_wrongly_rejected": bad_reject},
        "scaling": {"checks": scal_n, "passed": scal_ok, "what": f"per-serving energy unchanged, totals and used-cost scale linearly, for {len(REC)} recipes x 4 serving counts"},
        "food_rules": {"cost_lines_checked": rule_lines, "offered_products_that_break_the_rule": rule_viol, "lines_left_unknown_because_nothing_fits": rule_unknown, "rules": len(RULES)},
        "cases": cases,
    }


def write_doc(r: dict) -> None:
    q, s, sc, fr = r["queries"], r["swap_context_rules"], r["scaling"], r["food_rules"]
    dq = json.loads((ROOT / "evaluation/data_quality.json").read_text()) if (ROOT / "evaluation/data_quality.json").exists() else None
    mpath = ROOT / "evaluation/mutation.json"
    if mpath.exists():
        m = json.loads(mpath.read_text())
        f, e = m["filter_always_fits"], m["expectations_forget_milk"]
        mutation = (f"Two deliberate breakages, run by `python evaluation/mutation_check.py`: making the app's food-rule filter always say \"fits\" left "
                    f"**{f['offered_products_that_break_the_rule']}** offered products that break a rule (instead of 0); making the expectations believe milk has no "
                    f"allergen made {e['of'] - e['result_sets_exact']} of {e['of']} result sets differ ({e['result_sets_exact']}/{e['of']} exact instead of {e['of']}/{e['of']}). "
                    "An evaluation that cannot fail would be worthless, so this is checked, not assumed.")
    else:
        mutation = "Not run yet: `python evaluation/mutation_check.py`."
    rows = "\n".join(f"| {c['query']} | {', '.join(c['returned']) or '(none)'} | {'✓' if c['set_exact'] and c['order_exact'] else '✗'} | {'✓' if c['explanation_correct'] else '✗'} | {len(c['violations'])} |" for c in r["cases"])
    md = f"""# Evaluation: quality evidence

**Read this first.** These numbers measure whether the software follows its own documented rules (ranking, filters, swap contexts, scaling, food
rules) against answers **derived by hand from the seed files**, independently of the engine. They do **not** measure whether a recipe is good
cooking or a swap is good science: there is no gold standard for that, and the seed is small ({len(REC)} recipes, {len(ING)} ingredients, {len(SUBS)} sourced swaps).
Reproduce: `python evaluation/run_eval.py` (and `python evaluation/data_quality.py`). A test (`tests/test_evaluation.py`) fails if any of this regresses.

## 1. Recommendations from a pantry ({q['n']} queries)

| Measure | Result |
|---|---|
| Top-1 recipe is the expected one | {q['top1_correct']}/{q['n']} |
| Returned set equals the hand-derived set | {q['result_set_exact']}/{q['n']} |
| Order equals the hand-derived order (coverage, fewer missing, title) | {q['order_exact']}/{q['n']} |
| Recipes returned that break a filter (diet, allergen, lactose, time) | {q['constraint_violations']} |
| "You have x of y / still need" explanations and documented-swap hints correct | {q['explanations_correct']}/{q['n']} |
| Documented-swap hints found | {q['swap_hints_found']}/{q['swap_hints_expected']} |
| A food the graph does not know is reported as unresolved, not guessed | {q['unknown_food_listed_as_unresolved']}/1 |
| Latency, local, cold-free (p50 / p95) | {q['latency_ms_p50']} ms / {q['latency_ms_p95']} ms |

The cost-per-serving cap has no independent price source: it is checked against the same search run without the cap (a recipe is dropped if and only if its known cost exceeds the cap). Latency is local and says nothing about hosting.

| Query | Returned (in order) | Set and order | Explanation | Violations |
|---|---|---|---|---|
{rows}

## 2. Swaps are valid only where documented

Over every (recipe line, approved swap) pair ({s['recipe_line_x_swap_pairs']}): handled correctly **{s['pairs_handled_correctly']}/{s['recipe_line_x_swap_pairs']}**, invalid swaps wrongly accepted **{s['invalid_swaps_wrongly_accepted']}**, valid swaps wrongly rejected **{s['valid_swaps_wrongly_rejected']}**. "Handled correctly" means the option is shown with the right "works here / not proven" flag and the API accepts it (200) exactly when its contexts overlap the dish, and refuses it (422) otherwise.

## 3. Scaling and arithmetic

{sc['passed']}/{sc['checks']} checks pass: {sc['what']}.

## 4. Food rules never offer a product that breaks them

For each of {fr['rules']} rules (milk, lactose, gluten, nuts, peanuts, egg, soy, fish, sesame, colourings) and each recipe, {fr['cost_lines_checked']} cost lines were checked: **{fr['offered_products_that_break_the_rule']}** offered products break the rule; {fr['lines_left_unknown_because_nothing_fits']} lines were left as "price unknown" because no product with label data fits (the safe failure mode).

"""
    if dq:
        p, pr, lb = dq["products"], dq["price_observations"], dq["label_data"]
        md += f"""## 5. Data quality (snapshot {dq['snapshot_date']})

| Measure | Value |
|---|---|
| Ingredients with a CIQUAL profile | {dq['ingredients']['with_ciqual_profile']}/{dq['ingredients']['total']} |
| Nutrient coverage across ingredients | {', '.join(f"{k.replace('_g','')} {v}%" for k, v in dq['nutrient_coverage_pct'].items())} |
| Products with a French price / with 3 or more | {p['with_french_price']}/{p['total']} / {p['with_3plus_prices']}/{p['total']} |
| Ingredients with no priced product | {len(p['ingredients_with_no_priced_product'])} |
| Price observations / stores | {pr['total']} / {pr['stores']} |
| Age of each product's newest price (median / p90) | {pr['newest_age_days_median']} / {pr['newest_age_days_p90']} days |
| Products whose newest price is within 180 days | {pr['products_with_newest_price_within_180_days_pct']}% |
| Allergen or ingredient data present | {lb['allergen_or_ingredient_data_pct']}% |
| Declared origin | {lb['declared_origin_pct']}% |
| Additives listed / with a colourant | {lb['with_additives_listed_pct']}% / {lb['with_colourant_pct']}% |
| Lactose-free label | {lb['lactose_free_label_pct']}% |
| Label energy differs from the CIQUAL profile by more than 25% | {dq['label_vs_ciqual_energy']['differ_more_than_25pct']}/{dq['label_vs_ciqual_energy']['products_compared']} products ({dq['label_vs_ciqual_energy']['pct']}%) |
| Approved swaps, each with at least one source | {dq['swaps']['approved']}, {dq['swaps']['each_with_at_least_one_source']} (sources per swap: {dq['swaps']['sources_per_swap']}) |

Gaps shown to users, not hidden: unpriced products ({', '.join(p['unpriced'][:4])}), nutrients CIQUAL reports as "<x" or "traces" ({len(dq['nutrient_missing_examples'])} examples, e.g. {dq['nutrient_missing_examples'][0]}), and origin and additives that most labels do not carry.

## Does the evaluation notice a broken app? (mutation check)

{mutation}

## Known limits of this evaluation

- The expectations come from the same seed the app uses, so they check **internal consistency**, not external truth.
- {q['n']} queries and {len(REC)} recipes are a small sample. Ranking ties are broken by title, which is documented behaviour and not a preference.
- Nutrition is an ingredient-based estimate (CIQUAL), not a laboratory measurement; cooking changes are not modelled.
- Prices are crowd-sourced shelf observations from different stores and dates, not a live feed or a single basket.
"""
    (ROOT / "docs/evaluation.md").write_text(md)


if __name__ == "__main__":
    out = main()
    q = out["queries"]
    print(json.dumps({k: v for k, v in out.items() if k != "cases"}, indent=1))
