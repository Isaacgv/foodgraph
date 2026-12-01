#!/usr/bin/env python
"""Fetch real, priced products for each seed ingredient (Open Prices + Open Food Facts), cache raw JSON, write processed CSVs.

Open Prices lists products that actually have price observations, so every product we keep has at least one real price.
France only (price market scope), EUR only. Raw responses go to data/raw/ (git-ignored); processed CSVs are committed with attribution.
Run:  python pipelines/fetch_products.py [--per-ingredient 4] [--refresh]
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import time
import urllib.parse
import urllib.request
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw"
OUT = ROOT / "data" / "processed"
UA = {"User-Agent": "FoodGraphHackathon/0.1 (research prototype; contact via repository)"}
PRICES = "https://prices.openfoodfacts.org/api/v1"
OFF = "https://world.openfoodfacts.org/api/v2/product"
OFF_FIELDS = "code,product_name,brands,quantity,product_quantity,product_quantity_unit,nutriments,ingredients_text,allergens_tags,traces_tags,additives_tags,origins,origins_tags,manufacturing_places,countries_tags,labels_tags,categories_tags,nova_group,nutriscore_grade,image_front_small_url"


def get(url: str, cache: Path, refresh: bool) -> dict:
    if cache.exists() and not refresh:
        return json.loads(cache.read_text())
    for attempt in range(4):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=40) as r:
                data = json.load(r)
            cache.parent.mkdir(parents=True, exist_ok=True)
            cache.write_text(json.dumps(data, ensure_ascii=False))
            time.sleep(0.4)
            return data
        except Exception as exc:  # transient errors: back off, never fabricate
            time.sleep(2 * (attempt + 1))
            last = exc
    raise RuntimeError(f"failed {url}: {last}")


def pick_products(ing: dict, per: int, refresh: bool) -> list[dict]:
    rx, ex = re.compile(ing["name_regex"], re.I), (re.compile(ing["name_exclude"], re.I) if ing.get("name_exclude") else None)
    seen: dict[str, dict] = {}
    for tag in ing["off_categories"]:
        for page in (1, 2, 3):
            q = urllib.parse.urlencode({"categories_tags__contains": tag, "order_by": "-price_count", "size": 50, "page": page})
            data = get(f"{PRICES}/products?{q}", RAW / "openprices" / f"products_{ing['id']}_{tag.replace(':', '_')}_{page}.json", refresh)
            for p in data["items"]:
                name = p.get("product_name") or ""
                if p["code"] in seen or not p.get("price_count") or not rx.search(name) or (ex and ex.search(name)):
                    continue
                if not p.get("product_quantity") or p.get("product_quantity_unit") not in ("g", "ml", "l", "kg", "cl", None):
                    continue
                seen[p["code"]] = p
            if data.get("pages", 1) <= page:
                break
    return sorted(seen.values(), key=lambda p: -p["price_count"])[: per * 3]  # a few spare: some have no French price


def search_unpriced(ing: dict, per: int, refresh: bool) -> list[dict]:
    """Fallback when no French price exists: products from the OFF search index, kept WITHOUT prices (shown as unknown, never estimated)."""
    q = urllib.parse.urlencode({"q": ing["search_query"], "page_size": 8, "fields": "code,product_name,quantity,product_quantity,product_quantity_unit", "langs": "fr"})
    data = get(f"https://search.openfoodfacts.org/search?{q}", RAW / "off" / f"search_{ing['id']}.json", refresh)
    rx = re.compile(ing["name_regex"], re.I)
    out = []
    for h in data.get("hits", []):
        pn = h.get("product_name") if isinstance(h.get("product_name"), str) else ""
        if rx.search(pn) and h.get("product_quantity"):
            out.append({"code": h["code"], "product_name": pn, "product_quantity": h["product_quantity"], "product_quantity_unit": h.get("product_quantity_unit") or "g",
                        "quantity": h.get("quantity") or "", "brands": ""})
    return out[:per]


EGG_COUNT = re.compile(r"(?:x ?(\d+))|(?:(\d+) ?(?:gros |petits |moyens )?(?:œ|oe))", re.I)


def french_prices(code: str, refresh: bool) -> list[dict]:
    q = urllib.parse.urlencode({"product_code": code, "currency": "EUR", "size": 50, "order_by": "-date"})
    data = get(f"{PRICES}/prices?{q}", RAW / "openprices" / f"prices_{code}.json", refresh)
    out = []
    for p in data["items"]:
        loc = p.get("location") or {}
        if (loc.get("osm_address_country_code") or "").upper() != "FR" or p.get("price") is None:
            continue
        out.append({"id": p["id"], "price": p["price"], "currency": p["currency"], "date": p["date"], "price_is_discounted": bool(p.get("price_is_discounted")),
                    "store": loc.get("osm_name") or "", "city": loc.get("osm_address_city") or "", "location_id": p.get("location_id"), "proof_id": p.get("proof_id")})
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--per-ingredient", type=int, default=4)
    ap.add_argument("--refresh", action="store_true")
    a = ap.parse_args()
    ings = json.loads((ROOT / "data/seed/ingredients.json").read_text())["ingredients"]
    products, prices, report = [], [], []
    for ing in ings:
        kept = 0
        candidates = [(p, True) for p in pick_products(ing, a.per_ingredient, a.refresh)]
        for p, need_price in candidates + [(p, False) for p in (search_unpriced(ing, a.per_ingredient, a.refresh) if ing.get("search_query") else [])]:
            if kept >= a.per_ingredient:
                break
            pr = french_prices(p["code"], a.refresh)
            if need_price and not pr:
                continue
            off = get(f"{OFF}/{p['code']}.json?fields={OFF_FIELDS}", RAW / "off" / f"{p['code']}.json", a.refresh).get("product") or {}
            qty, unit = float(p["product_quantity"]), p.get("product_quantity_unit") or "g"
            grams_or_ml = qty * {"kg": 1000, "l": 1000, "cl": 10}.get(unit, 1)
            kind = "ml" if unit in ("ml", "l", "cl") else "g"
            if ing.get("unit") == "egg":                     # eggs are sold by count; the OFF weight is the whole box
                m = EGG_COUNT.search(p["product_name"] + " " + (p.get("quantity") or ""))
                if not m:
                    continue
                grams_or_ml, kind = float(m.group(1) or m.group(2)), "unit"
            n = off.get("nutriments") or {}
            products.append({"barcode": p["code"], "ingredient_id": ing["id"], "name": p["product_name"], "brand": (p.get("brands") or "").split(",")[0].strip(),
                             "package_quantity": grams_or_ml, "package_unit": kind, "quantity_text": p.get("quantity") or "",
                             "kcal_100": n.get("energy-kcal_100g", ""), "protein_100": n.get("proteins_100g", ""), "carbs_100": n.get("carbohydrates_100g", ""),
                             "fat_100": n.get("fat_100g", ""), "fiber_100": n.get("fiber_100g", ""), "sugars_100": n.get("sugars_100g", ""), "salt_100": n.get("salt_100g", ""),
                             "allergens": ";".join(t.split(":")[-1] for t in off.get("allergens_tags") or []), "traces": ";".join(t.split(":")[-1] for t in off.get("traces_tags") or []),
                             "origins": off.get("origins") or "", "manufacturing_places": off.get("manufacturing_places") or "",
                             "countries": ";".join(t.split(":")[-1] for t in off.get("countries_tags") or []), "labels": ";".join(t.split(":")[-1] for t in (off.get("labels_tags") or [])[:40]),
                             "additives": ";".join(t.split(":")[-1] for t in off.get("additives_tags") or []), "nova": off.get("nova_group") or "", "nutriscore": off.get("nutriscore_grade") or "", "ingredients_text": (off.get("ingredients_text") or "")[:400],
                             "source": "Open Food Facts via Open Prices", "retrieved": date.today().isoformat()})
            for x in pr[:12]:
                prices.append({"price_id": x["id"], "barcode": p["code"], **{k: x[k] for k in ("price", "currency", "date", "price_is_discounted", "store", "city")}})
            kept += 1
        report.append((ing["id"], kept))
        print(f"{ing['id']:24s} products kept: {kept}", flush=True)
    OUT.mkdir(parents=True, exist_ok=True)
    for name, rows in (("products.csv", products), ("price_observations.csv", prices)):
        with open(OUT / name, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
    print(f"wrote {len(products)} products and {len(prices)} price observations")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
