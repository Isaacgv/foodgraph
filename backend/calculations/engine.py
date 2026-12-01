"""Deterministic recipe maths: scaling, unit conversion, nutrition totals and cost. No LLM, no database.

Rules (from the project spec):
  * a missing value is never zero: totals carry a coverage count and say what is missing;
  * volume<->mass uses the ingredient's own density (g_per_ml); without it the line is NOT converted and is reported;
  * cost is shown two ways: consumed (the part of the pack you use) and checkout (whole packs you must buy);
  * prices come from dated observations; the median of the most recent ones is used and the spread is reported.
"""
from __future__ import annotations

import math
import statistics
from dataclasses import dataclass, field
from datetime import date

NUTRIENTS = ("kcal", "protein_g", "carbs_g", "fat_g", "sugars_g", "fiber_g", "saturated_fat_g", "salt_g")
RECENT_N = 6                # observations used for a product's price
STALE_DAYS = 180            # an observation older than this makes the price "old"


@dataclass
class Line:
    ing_id: str
    ing_name: str
    amount: float          # as written in the recipe (already scaled)
    unit: str              # g | ml | unit
    optional: bool = False
    note: str = ""
    substituted_for: str | None = None   # original ingredient id when this line comes from a substitution


def grams_of(line: Line, facts: dict) -> tuple[float | None, str | None]:
    """Grams for one line, or (None, reason). Never guesses a density."""
    ing = facts["ingredient"]
    if line.unit == "g":
        return line.amount, None
    if line.unit == "ml":
        d = ing.get("g_per_ml")
        return (line.amount * d, None) if d else (None, f"no density recorded for {line.ing_name}")
    if line.unit == "unit":
        u = ing.get("unit_g")
        return (line.amount * u, None) if u else (None, f"no unit weight recorded for {line.ing_name}")
    return None, f"unknown unit {line.unit}"


def nutrition(lines: list[Line], facts: dict[str, dict], servings: float) -> dict:
    total = {k: 0.0 for k in NUTRIENTS}
    known = {k: 0 for k in NUTRIENTS}
    n_lines = 0
    gaps: list[dict] = []
    per_line = []
    for ln in lines:
        if ln.optional:
            continue
        n_lines += 1
        f = facts[ln.ing_id]
        g, why = grams_of(ln, f)
        prof = (f.get("profile") or {}).get("values", {})
        texts = (f.get("profile") or {}).get("texts", {})
        row = {"ingredient_id": ln.ing_id, "grams": None if g is None else round(g, 1), "nutrients": {}}
        if g is None:
            gaps.append({"ingredient_id": ln.ing_id, "nutrient": "all", "reason": why})
            per_line.append(row); continue
        for k in NUTRIENTS:
            if k in prof:
                v = g * prof[k] / 100
                total[k] += v; known[k] += 1
                row["nutrients"][k] = round(v, 2)
            else:
                gaps.append({"ingredient_id": ln.ing_id, "nutrient": k, "reason": f"CIQUAL value '{texts[k]}'" if k in texts else "not available in the source"})
        per_line.append(row)
    return {"total": {k: round(v, 2) for k, v in total.items()}, "per_serving": {k: round(v / servings, 2) for k, v in total.items()},
            "coverage": {k: {"lines_with_value": known[k], "lines": n_lines} for k in NUTRIENTS}, "gaps": gaps, "lines": per_line,
            "complete": all(known[k] == n_lines for k in NUTRIENTS),
            "note": "Estimate from ingredient composition (CIQUAL), not a laboratory measurement. Cooking changes are not modelled."}


def product_price(prod: dict, today: date) -> dict | None:
    obs = [o for o in prod.get("observations", []) if o.get("amount") is not None][:RECENT_N]
    if not obs:
        return None
    amounts = [o["amount"] for o in obs]
    newest = max(o["date"] for o in obs)
    age = (today - date.fromisoformat(newest)).days
    return {"price": round(statistics.median(amounts), 2), "min": min(amounts), "max": max(amounts), "n": len(obs), "newest": newest, "age_days": age,
            "old": age > STALE_DAYS, "stores": sorted({o["store"] for o in obs if o["store"]})[:4], "basis": f"median of the {len(obs)} most recent observations"}


def need_in_pack_units(line: Line, prod: dict, facts: dict) -> tuple[float | None, str | None]:
    """How much of this product the line needs, in the product's own unit (g, ml or unit)."""
    pu = prod["package_unit"]
    ing = facts["ingredient"]
    if pu == "unit":
        if line.unit == "unit":
            return line.amount, None
        g, why = grams_of(line, facts)
        u = ing.get("unit_g")
        return (g / u, None) if g is not None and u else (None, why or "no unit weight")
    if pu == "g":
        g, why = grams_of(line, facts)
        return (g, None) if g is not None else (None, why)
    if pu == "ml":
        if line.unit == "ml":
            return line.amount, None
        g, why = grams_of(line, facts)
        d = ing.get("g_per_ml")
        return (g / d, None) if g is not None and d else (None, why or "no density")


def cost(lines: list[Line], facts: dict[str, dict], choice: dict[str, str], today: date, ok=None) -> dict:
    """Per line: the chosen product (or the cheapest by price per pack unit) and both cost views."""
    out, consumed, checkout, priced, needed = [], 0.0, 0.0, 0, 0
    for ln in lines:
        if ln.optional:
            continue
        f = facts[ln.ing_id]
        if f["ingredient"].get("ignore_price"):
            out.append({"ingredient_id": ln.ing_id, "status": "not_tracked", "reason": "tap water is not priced"}); continue
        needed += 1
        cands, excluded = [], 0
        for p in f["products"]:
            if ok is not None and not ok(p, f["ingredient"]):
                excluded += 1
                continue
            pr = product_price(p, today)
            need, why = need_in_pack_units(ln, p, f)
            if pr and need is not None and p.get("package_quantity"):
                cands.append((pr["price"] / p["package_quantity"], p, pr, need))
        if not cands:
            out.append({"ingredient_id": ln.ing_id, "status": "unknown", "excluded": excluded,
                        "reason": "no product that fits your food rules has a known price" if excluded else "no product with a price observation matches this ingredient"}); continue
        pick = next((c for c in cands if c[1]["barcode"] == choice.get(ln.ing_id)), None) or min(cands, key=lambda c: c[0])
        _, p, pr, need = pick
        pack = p["package_quantity"]
        cons = need / pack * pr["price"]
        packs = math.ceil(need / pack - 1e-9)
        chk = packs * pr["price"]
        consumed += cons; checkout += chk; priced += 1
        out.append({"ingredient_id": ln.ing_id, "status": "priced", "barcode": p["barcode"], "product": p["name"], "brand": p.get("brand"), "pack": f"{pack:g} {p['package_unit']}",
                    "need": round(need, 2), "need_unit": p["package_unit"], "consumed_eur": round(cons, 2), "packs": packs, "checkout_eur": round(chk, 2), "price": pr,
                    "chosen_by": "you" if choice.get(ln.ing_id) == p["barcode"] else "cheapest per unit among matching products", "excluded": excluded,
                    "options": [{"barcode": c[1]["barcode"], "name": c[1]["name"], "pack": f"{c[1]['package_quantity']:g} {c[1]['package_unit']}", "price": c[2]["price"]} for c in sorted(cands, key=lambda c: c[0])]})
    return {"consumed_eur": round(consumed, 2), "checkout_eur": round(checkout, 2), "lines": out, "coverage": {"priced": priced, "lines": needed},
            "complete": priced == needed,
            "note": "Consumed = the part of each pack the recipe uses. Checkout = whole packs to buy if you have none. Prices are dated shelf observations from several stores, not a basket from one store."}


def scale(amount: float, original_servings: float, servings: float) -> float:
    return amount * servings / original_servings


def apply_substitution(line: Line, facts_from: dict, facts_to: dict[str, dict], sub: dict, servings_scaled_line: Line) -> tuple[list[Line], list[str]]:
    """Replace one scaled line by its documented replacement lines. Returns (new lines, warnings)."""
    warns: list[str] = []
    out: list[Line] = []
    for rep in sub["replacements"]:
        tgt = facts_to[rep["ing"]]["ingredient"]
        if rep.get("ml_per_unit") is not None:
            if line.unit == "unit":
                units = line.amount
            else:
                g, why = grams_of(line, facts_from)
                u = facts_from["ingredient"].get("unit_g")
                if g is None or not u:
                    warns.append(why or "cannot express the original in units"); continue
                units = g / u
            out.append(Line(rep["ing"], tgt["name"], rep["ml_per_unit"] * units, "ml", note=rep.get("note", ""), substituted_for=line.ing_id))
        elif rep.get("volume_ratio") is not None:
            if line.unit == "ml":
                ml = line.amount
            else:
                g, why = grams_of(line, facts_from)
                d = facts_from["ingredient"].get("g_per_ml")
                if g is None or not d:
                    warns.append(why or f"no density for {line.ing_name}: ratio by volume cannot be applied"); continue
                ml = g / d
            out.append(Line(rep["ing"], tgt["name"], ml * rep["volume_ratio"], "ml", note=rep.get("note", ""), substituted_for=line.ing_id))
    return out, warns
