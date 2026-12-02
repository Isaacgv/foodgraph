# Data licences and attribution

| Data | Source | Licence | How it is used here |
|---|---|---|---|
| Nutrient composition of 3,484 foods (26 used as ingredient profiles) | [Ciqual 2025](https://entrepot.recherche.data.gouv.fr/dataset.xhtml?persistentId=doi:10.57745/RDMHWY), Anses | Licence Ouverte / Etalab 2.0 | Generic per-100 g profiles; searchable index for discovery. Attribution: Anses, Ciqual 2025 |
| 98 packaged products (name, brand, pack size, declared nutrition, allergens, origins) | [Open Food Facts](https://world.openfoodfacts.org/data) | ODbL 1.0 database, DbCL contents | `data/processed/products.csv` is a derived database and stays under **ODbL** (share-alike); © Open Food Facts contributors. Product images are not used (CC BY-SA) |
| 881 price observations, France, EUR | [Open Prices](https://prices.openfoodfacts.org/) | ODbL 1.0 | `data/processed/price_observations.csv`, same share-alike and attribution |
| Identity lookups | [Wikidata](https://www.wikidata.org/) | CC0 | Live lookup only; nothing stored |
| Substitution facts | NC State Extension, University of Arkansas Extension, University of Illinois Extension, NDSU Extension (FN198, hosted by Purdue Extension), UC Cooperative Extension | Facts cited; pages not copied or redistributed | Each approved substitution lists the pages the authors opened and read; quantities are converted with flagged assumptions |
| 20 recipes | Written for this project | CC0 | Original wording; quantities are typical home quantities, not copied from a book or site |
| Emoji | Your system's emoji font | n/a | No photographs are used, so no image licences apply |

Checksums, versions and record counts: [data/manifest.json](data/manifest.json). Large raw downloads are not committed; `pipelines/` rebuilds everything.

**Known data-quality facts (shown in the app, not hidden):** Open Food Facts nutrition is crowd-sourced and sometimes inconsistent (for example two butters declared at 547 and 726 kcal/100 g); prices come from different stores and dates; baking powder and Emmental have very few French observations; origin is declared on only part of the products. Unknown stays unknown.

**Additives and labels:** additive codes and label flags (lactose-free, no colourings) come from the same Open Food Facts records. The additive "class" shown in the app is derived from the E-number range and is approximate.
