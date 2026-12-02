"""Recipe maths: the invariants in the spec section 6 plus the unknown-is-not-zero rules."""
from datetime import date

import pytest

from backend.calculations import engine as calc


def facts(ing_id="ing_a", kcal=364, g_per_ml=None, unit_g=None, products=None, profile=True):
    return {"ingredient": {"id": ing_id, "name": ing_id, "g_per_ml": g_per_ml, "unit_g": unit_g},
            "profile": {"values": {"kcal": kcal, "protein_g": 10.0}, "texts": {}} if profile else None, "products": products or []}


def product(price, pack=1000, unit="g", obs_date="2026-11-20", barcode="1"):
    return {"barcode": barcode, "name": "p", "package_quantity": pack, "package_unit": unit,
            "observations": [{"amount": price, "date": obs_date, "store": "S", "city": "C"}]}


def test_spec_example_flour_milk_egg():
    f = {"f": facts("f", 364), "m": facts("m", 50, g_per_ml=1.0), "e": facts("e", 143, unit_g=100)}
    lines = [calc.Line("f", "f", 100, "g"), calc.Line("m", "m", 250, "ml"), calc.Line("e", "e", 1, "unit")]
    n2 = calc.nutrition(lines, f, 2)
    assert n2["total"]["kcal"] == pytest.approx(632) and n2["per_serving"]["kcal"] == pytest.approx(316)
    lines4 = [calc.Line(l.ing_id, l.ing_name, calc.scale(l.amount, 2, 4), l.unit) for l in lines]
    n4 = calc.nutrition(lines4, f, 4)
    assert n4["total"]["kcal"] == pytest.approx(1264) and n4["per_serving"]["kcal"] == pytest.approx(316)   # serving invariance


def test_missing_nutrient_is_incomplete_not_zero():
    f = {"a": facts("a", 100), "b": facts("b", profile=False)}
    n = calc.nutrition([calc.Line("a", "a", 100, "g"), calc.Line("b", "b", 100, "g")], f, 1)
    assert n["total"]["kcal"] == 100 and n["complete"] is False
    assert n["coverage"]["kcal"] == {"lines_with_value": 1, "lines": 2} and any(g["ingredient_id"] == "b" for g in n["gaps"])


def test_volume_without_density_is_not_converted():
    f = {"a": facts("a")}
    n = calc.nutrition([calc.Line("a", "a", 100, "ml")], f, 1)
    assert n["total"]["kcal"] == 0 and n["complete"] is False and "no density" in n["gaps"][0]["reason"]


def test_cost_consumed_vs_checkout():
    f = {"a": facts("a", products=[product(2.0, 1000)])}
    c = calc.cost([calc.Line("a", "a", 100, "g")], f, {}, date(2026, 12, 1))
    assert c["consumed_eur"] == pytest.approx(0.20) and c["checkout_eur"] == pytest.approx(2.0) and c["complete"]
    c2 = calc.cost([calc.Line("a", "a", 1500, "g")], f, {}, date(2026, 12, 1))
    assert c2["checkout_eur"] == pytest.approx(4.0)                     # ceil(1.5 packs) = 2 packs


def test_cost_unknown_when_no_price_and_cheapest_chosen():
    f = {"a": facts("a", products=[]), "b": facts("b", products=[product(3, 1000, barcode="x"), product(1, 1000, barcode="y")])}
    c = calc.cost([calc.Line("a", "a", 100, "g"), calc.Line("b", "b", 100, "g")], f, {}, date(2026, 12, 1))
    assert c["complete"] is False and c["lines"][0]["status"] == "unknown"
    assert c["lines"][1]["barcode"] == "y" and c["consumed_eur"] == pytest.approx(0.10)       # unknown is not zero: coverage 1/2
    c = calc.cost([calc.Line("b", "b", 100, "g")], f, {"b": "x"}, date(2026, 12, 1))
    assert c["lines"][0]["barcode"] == "x" and c["lines"][0]["chosen_by"] == "you"


def test_eggs_sold_by_count_and_old_price_flag():
    f = {"e": facts("e", unit_g=58, products=[product(3.0, 6, "unit", obs_date="2025-01-01")])}
    c = calc.cost([calc.Line("e", "e", 2, "unit")], f, {}, date(2026, 12, 1))
    assert c["consumed_eur"] == pytest.approx(1.0) and c["lines"][0]["price"]["old"] is True


def test_substitution_per_unit_and_ratio():
    egg = facts("egg", unit_g=58)
    banana, flax, water = facts("banana"), facts("flax"), facts("water")
    sub = {"replacements": [{"ing": "banana", "ml_per_unit": 59.0, "volume_ratio": None, "note": ""}]}
    lines, warns = calc.apply_substitution(calc.Line("egg", "egg", 3, "unit"), egg, {"banana": banana}, sub, None)
    assert lines[0].amount == pytest.approx(177) and lines[0].unit == "ml" and not warns
    butter, oil = facts("butter", g_per_ml=0.91), facts("oil", g_per_ml=0.92)
    sub2 = {"replacements": [{"ing": "oil", "ml_per_unit": None, "volume_ratio": 0.875, "note": ""}]}
    lines, _ = calc.apply_substitution(calc.Line("butter", "butter", 91, "g"), butter, {"oil": oil}, sub2, None)
    assert lines[0].amount == pytest.approx(87.5)                       # 91 g = 100 ml butter -> 87.5 ml oil
    nodens = facts("butter")
    lines, warns = calc.apply_substitution(calc.Line("butter", "butter", 91, "g"), nodens, {"oil": oil}, sub2, None)
    assert lines == [] and warns
