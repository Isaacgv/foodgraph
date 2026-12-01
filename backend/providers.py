"""External discovery providers behind a common shape. All network calls have timeouts, bounded retries and a clear failure result:
an outage is reported as an outage, never as 'no match'. Tests inject a fake `fetch` (recorded fixtures, labelled as such).
"""
from __future__ import annotations

import json
import time
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

from rapidfuzz import fuzz

from backend.graph.adapter import fold

UA = {"User-Agent": "FoodGraphHackathon/0.1 (research prototype)"}
ROOT = Path(__file__).resolve().parent.parent
_CIQUAL: list[dict] | None = None


class ProviderError(Exception):
    pass


def http_json(url: str, timeout: float = 6.0, retries: int = 1) -> dict:
    last: Exception | None = None
    for attempt in range(retries + 1):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
                return json.load(r)
        except Exception as exc:  # network, timeout, HTTP 429/5xx: retry once, then report
            last = exc
            time.sleep(0.4 * (attempt + 1))
    raise ProviderError(f"{type(last).__name__}")


@dataclass
class ProviderResult:
    provider: str
    status: str                       # ok | no_match | failed
    candidates: list[dict] = field(default_factory=list)
    error: str = ""
    cached: bool = False


def ciqual_index() -> list[dict]:
    global _CIQUAL
    if _CIQUAL is None:
        _CIQUAL = json.loads((ROOT / "data/processed/ciqual_index.json").read_text())
        for f in _CIQUAL:
            f["_fold"] = fold(f["name"] + " " + f["sci"])
    return _CIQUAL


def search_ciqual(terms: list[str], limit: int = 6) -> ProviderResult:
    """Offline: match French or scientific names in the CIQUAL table. Several preparation states stay separate candidates."""
    scored = []
    for f in ciqual_index():
        best = max((fuzz.token_set_ratio(fold(t), f["_fold"]) if len(fold(t).split()) > 1 else (100 if fold(t) in f["_fold"].split() else fuzz.partial_ratio(fold(t), f["_fold"]) * 0.85) for t in terms), default=0)
        if best >= 80:
            scored.append((best, -len(f["name"]), f))
    scored.sort(key=lambda x: (-x[0], x[1]))
    cands = [{"provider": "ciqual", "external_id": f"ciqual:{f['code']}", "name": f["name"], "scientific_name": f["sci"], "group": f["group"], "values": f["values"], "texts": f["texts"],
              "source_id": "src_ciqual", "match_score": round(s), "preparation_note": "CIQUAL lists raw, cooked and processed foods separately: check the preparation state in the name."} for s, _, f in scored[:limit]]
    return ProviderResult("ciqual", "ok" if cands else "no_match", cands)


def wikidata_labels(text: str, fetch=http_json) -> ProviderResult:
    """Identity and aliases: English/other-language text -> French labels (to reach CIQUAL names). Evidence of identity only, not nutrition."""
    try:
        s = fetch("https://www.wikidata.org/w/api.php?" + urllib.parse.urlencode({"action": "wbsearchentities", "search": text, "language": "en", "limit": 4, "format": "json", "type": "item"}))
        ids = [x["id"] for x in s.get("search", [])]
        if not ids:
            return ProviderResult("wikidata", "no_match")
        e = fetch("https://www.wikidata.org/w/api.php?" + urllib.parse.urlencode({"action": "wbgetentities", "ids": "|".join(ids), "props": "labels|descriptions", "languages": "fr|en", "format": "json"}))
        out = []
        for q in ids:
            ent = e.get("entities", {}).get(q, {})
            fr, en = ent.get("labels", {}).get("fr", {}).get("value"), ent.get("labels", {}).get("en", {}).get("value")
            desc = ent.get("descriptions", {}).get("en", {}).get("value", "")
            if fr or en:
                out.append({"provider": "wikidata", "external_id": f"wikidata:{q}", "name": en or fr, "fr_label": fr, "description": desc, "url": f"https://www.wikidata.org/wiki/{q}"})
        return ProviderResult("wikidata", "ok" if out else "no_match", out)
    except ProviderError as exc:
        return ProviderResult("wikidata", "failed", error=str(exc))


def off_product(barcode: str, fetch=http_json) -> ProviderResult:
    fields = "code,product_name,brands,quantity,product_quantity,product_quantity_unit,nutriments,allergens_tags,origins,countries_tags,ingredients_text"
    try:
        d = fetch(f"https://world.openfoodfacts.org/api/v2/product/{urllib.parse.quote(barcode)}.json?fields={fields}")
    except ProviderError as exc:
        return ProviderResult("openfoodfacts", "failed", error=str(exc))
    if d.get("status") == 0 or not d.get("product"):
        return ProviderResult("openfoodfacts", "no_match")
    p = d["product"]; n = p.get("nutriments") or {}
    return ProviderResult("openfoodfacts", "ok", [{"provider": "openfoodfacts", "external_id": f"off:{barcode}", "barcode": barcode, "name": p.get("product_name") or "(no name)", "brand": (p.get("brands") or "").split(",")[0].strip(),
        "quantity_text": p.get("quantity") or "", "package_quantity": p.get("product_quantity"), "package_unit": p.get("product_quantity_unit") or "g",
        "kcal_100": n.get("energy-kcal_100g"), "protein_100": n.get("proteins_100g"), "carbs_100": n.get("carbohydrates_100g"), "fat_100": n.get("fat_100g"),
        "allergens": [t.split(":")[-1] for t in p.get("allergens_tags") or []], "origins": p.get("origins") or "", "source_id": "src_off"}])


def off_search(text: str, fetch=http_json) -> ProviderResult:
    try:
        d = fetch("https://search.openfoodfacts.org/search?" + urllib.parse.urlencode({"q": text, "page_size": 6, "fields": "code,product_name,brands,quantity", "langs": "fr"}))
    except ProviderError as exc:
        return ProviderResult("openfoodfacts", "failed", error=str(exc))
    out = []
    for h in d.get("hits", []):
        name = h.get("product_name") if isinstance(h.get("product_name"), str) else ""
        if name:
            b = h.get("brands")
            out.append({"provider": "openfoodfacts", "external_id": f"off:{h['code']}", "barcode": h["code"], "name": name, "brand": (b[0] if isinstance(b, list) and b else b or "").replace("xx:", ""), "quantity_text": h.get("quantity") or "", "source_id": "src_off"})
    return ProviderResult("openfoodfacts", "ok" if out else "no_match", out)


def open_prices(barcode: str, fetch=http_json) -> list[dict]:
    d = fetch("https://prices.openfoodfacts.org/api/v1/prices?" + urllib.parse.urlencode({"product_code": barcode, "currency": "EUR", "size": 30, "order_by": "-date"}))
    out = []
    for p in d.get("items", []):
        loc = p.get("location") or {}
        if (loc.get("osm_address_country_code") or "").upper() == "FR" and p.get("price") is not None:
            out.append({"id": p["id"], "price": p["price"], "date": p["date"], "discounted": bool(p.get("price_is_discounted")), "store": loc.get("osm_name") or "", "city": loc.get("osm_address_city") or ""})
    return out
