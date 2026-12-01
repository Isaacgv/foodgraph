#!/usr/bin/env python
"""Write data/manifest.json: every source with URL, version, retrieval date, licence, checksum and record count."""
import csv
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def rows(p: Path) -> int:
    return sum(1 for _ in csv.DictReader(open(p, encoding="utf-8")))


def main() -> None:
    P, S = ROOT / "data/processed", ROOT / "data/seed"
    items = [
        {"id": "ciqual", "title": "Ciqual 2025 food composition table", "url": "https://entrepot.recherche.data.gouv.fr/dataset.xhtml?persistentId=doi:10.57745/RDMHWY", "version": "2025 (file dated 2025-11-03)", "retrieved": "2026-12-01",
         "license": "Licence Ouverte / Etalab 2.0", "attribution": "Anses, Table de composition nutritionnelle des aliments Ciqual 2025", "raw_sha256": sha(ROOT / "data/raw/ciqual_2025.xlsx") if (ROOT / "data/raw/ciqual_2025.xlsx").exists() else None,
         "records": {"foods_in_index": len(json.loads((P / "ciqual_index.json").read_text())), "ingredient_profiles": rows(P / "nutrition.csv")}, "transformation": "pipelines/ciqual.py, pipelines/ciqual_index.py", "processed": {"nutrition.csv": sha(P / "nutrition.csv"), "ciqual_index.json": sha(P / "ciqual_index.json")}},
        {"id": "openfoodfacts", "title": "Open Food Facts products", "url": "https://world.openfoodfacts.org/data", "version": "live API snapshot", "retrieved": "2026-12-01", "license": "ODbL 1.0 (database), DbCL (contents), CC BY-SA (images, not used)",
         "attribution": "Open Food Facts contributors", "records": {"products": rows(P / "products.csv")}, "transformation": "pipelines/fetch_products.py", "processed": {"products.csv": sha(P / "products.csv")},
         "note": "Share-alike: the derived products.csv is distributed under ODbL with this attribution."},
        {"id": "openprices", "title": "Open Prices observations (France, EUR)", "url": "https://prices.openfoodfacts.org/", "version": "live API snapshot", "retrieved": "2026-12-01", "license": "ODbL 1.0",
         "attribution": "Open Food Facts / Open Prices contributors", "records": {"price_observations": rows(P / "price_observations.csv")}, "transformation": "pipelines/fetch_products.py", "processed": {"price_observations.csv": sha(P / "price_observations.csv")}},
        {"id": "curated", "title": "Recipes, ingredient conversions and substitutions", "url": "", "version": "seed 2026-12-01", "retrieved": "2026-12-01", "license": "CC0 (recipes, written for this project); substitution facts cite the extension pages listed in sources.json",
         "records": {"recipes": len(json.loads((S / "recipes.json").read_text())["recipes"]), "ingredients": len(json.loads((S / "ingredients.json").read_text())["ingredients"]), "approved_substitutions": len(json.loads((S / "substitutions.json").read_text())["substitutions"])},
         "processed": {f.name: sha(f) for f in sorted(S.glob("*.json"))}},
        {"id": "wikidata", "title": "Wikidata (live lookup only, nothing stored)", "url": "https://www.wikidata.org/", "license": "CC0", "records": {}},
    ]
    (ROOT / "data/manifest.json").write_text(json.dumps({"generated": "2026-12-01", "sources": items}, indent=1))
    print("wrote data/manifest.json")


if __name__ == "__main__":
    main()
