# Evaluation: quality evidence

**Read this first.** These numbers measure whether the software follows its own documented rules (ranking, filters, swap contexts, scaling, food
rules) against answers **derived by hand from the seed files**, independently of the engine. They do **not** measure whether a recipe is good
cooking or a swap is good science: there is no gold standard for that, and the seed is small (20 recipes, 26 ingredients, 9 sourced swaps).
Reproduce: `python evaluation/run_eval.py` (and `python evaluation/data_quality.py`). A test (`tests/test_evaluation.py`) fails if any of this regresses.

## 1. Recommendations from a pantry (25 queries)

| Measure | Result |
|---|---|
| Top-1 recipe is the expected one | 25/25 |
| Returned set equals the hand-derived set | 25/25 |
| Order equals the hand-derived order (coverage, fewer missing, title) | 25/25 |
| Recipes returned that break a filter (diet, allergen, lactose, time) | 0 |
| "You have x of y / still need" explanations and documented-swap hints correct | 25/25 |
| Documented-swap hints found | 23/23 |
| A food the graph does not know is reported as unresolved, not guessed | 1/1 |
| Latency, local, cold-free (p50 / p95) | 37.7 ms / 42.6 ms |

The cost-per-serving cap has no independent price source: it is checked against the same search run without the cap (a recipe is dropped if and only if its known cost exceeds the cap). Latency is local and says nothing about hosting.

| Query | Returned (in order) | Set and order | Explanation | Violations |
|---|---|---|---|---|
| flour, milk, banana | rec_banana_porridge, rec_overnight_oats, rec_banana_oat_pancakes, rec_cheese_pasta_bake, rec_crepes, rec_banana_muffins, rec_banana_bread, rec_pancakes, rec_cheese_omelette, rec_rice_pudding, rec_yogurt_flatbreads, rec_oat_cookies, rec_wholemeal_pancakes, rec_yogurt_cake, rec_apple_oat_muffins | ✓ | ✓ | 0 |
| pasta and tomatoes | rec_garlic_pasta, rec_spaghetti_tomato, rec_tomato_soup, rec_tomato_rice, rec_cheese_pasta_bake | ✓ | ✓ | 0 |
| eggs, milk, cheese | rec_cheese_omelette, rec_onion_omelette, rec_banana_oat_pancakes, rec_cheese_pasta_bake, rec_crepes, rec_pancakes, rec_wholemeal_pancakes, rec_rice_pudding, rec_banana_muffins, rec_banana_porridge, rec_banana_bread, rec_oat_cookies, rec_yogurt_cake, rec_overnight_oats, rec_apple_oat_muffins | ✓ | ✓ | 0 |
| rice, milk, sugar | rec_rice_pudding, rec_crepes, rec_pancakes, rec_tomato_rice, rec_cheese_omelette, rec_banana_muffins, rec_banana_porridge, rec_banana_oat_pancakes, rec_cheese_pasta_bake, rec_wholemeal_pancakes, rec_yogurt_cake, rec_overnight_oats, rec_apple_oat_muffins | ✓ | ✓ | 0 |
| oats, milk, banana, honey | rec_banana_porridge, rec_overnight_oats, rec_banana_oat_pancakes, rec_wholemeal_pancakes, rec_cheese_omelette, rec_rice_pudding, rec_banana_muffins, rec_cheese_pasta_bake, rec_crepes, rec_banana_bread, rec_pancakes, rec_oat_cookies, rec_apple_oat_muffins | ✓ | ✓ | 0 |
| everything for pancakes | rec_pancakes, rec_crepes, rec_banana_muffins, rec_cheese_omelette, rec_rice_pudding, rec_banana_bread, rec_oat_cookies, rec_wholemeal_pancakes, rec_yogurt_cake, rec_banana_oat_pancakes, rec_cheese_pasta_bake, rec_yogurt_flatbreads, rec_onion_omelette, rec_apple_oat_muffins, rec_banana_porridge, rec_overnight_oats | ✓ | ✓ | 0 |
| everything for banana bread | rec_banana_bread, rec_oat_cookies, rec_banana_muffins, rec_pancakes, rec_banana_oat_pancakes, rec_crepes, rec_cheese_omelette, rec_yogurt_flatbreads, rec_wholemeal_pancakes, rec_yogurt_cake, rec_onion_omelette, rec_cheese_pasta_bake, rec_apple_oat_muffins, rec_rice_pudding, rec_banana_porridge, rec_overnight_oats | ✓ | ✓ | 0 |
| only an egg | rec_onion_omelette, rec_cheese_omelette, rec_banana_oat_pancakes, rec_crepes, rec_banana_bread, rec_pancakes, rec_oat_cookies, rec_wholemeal_pancakes, rec_yogurt_cake, rec_banana_muffins, rec_apple_oat_muffins | ✓ | ✓ | 0 |
| only a banana | rec_banana_porridge, rec_banana_oat_pancakes, rec_banana_bread, rec_overnight_oats, rec_banana_muffins | ✓ | ✓ | 0 |
| only an onion | rec_onion_omelette, rec_tomato_soup, rec_tomato_rice, rec_spaghetti_tomato | ✓ | ✓ | 0 |
| only oats | rec_banana_porridge, rec_banana_oat_pancakes, rec_oat_cookies, rec_overnight_oats, rec_apple_oat_muffins | ✓ | ✓ | 0 |
| flour and milk, no staples assumed | rec_banana_porridge, rec_cheese_pasta_bake, rec_crepes, rec_pancakes, rec_overnight_oats, rec_apple_oat_muffins, rec_banana_muffins, rec_cheese_omelette, rec_rice_pudding, rec_yogurt_flatbreads, rec_banana_oat_pancakes, rec_banana_bread, rec_oat_cookies, rec_wholemeal_pancakes, rec_yogurt_cake | ✓ | ✓ | 0 |
| flour, milk, banana, vegan | (none) | ✓ | ✓ | 0 |
| pasta, tomatoes, vegan | rec_garlic_pasta, rec_spaghetti_tomato, rec_tomato_soup, rec_tomato_rice | ✓ | ✓ | 0 |
| flour, milk, egg, no gluten | rec_cheese_omelette, rec_onion_omelette, rec_rice_pudding | ✓ | ✓ | 0 |
| egg, milk, cheese, no egg | rec_cheese_pasta_bake, rec_rice_pudding, rec_banana_porridge, rec_overnight_oats | ✓ | ✓ | 0 |
| rice, milk, sugar, under 30 min | rec_crepes, rec_pancakes, rec_cheese_omelette, rec_banana_porridge, rec_banana_oat_pancakes, rec_wholemeal_pancakes, rec_overnight_oats | ✓ | ✓ | 0 |
| flour, milk, egg, under 20 min | rec_cheese_omelette, rec_onion_omelette, rec_banana_oat_pancakes, rec_banana_porridge, rec_overnight_oats | ✓ | ✓ | 0 |
| flour, milk, banana, no lactose | (none) | ✓ | ✓ | 0 |
| pasta night | rec_garlic_pasta, rec_spaghetti_tomato, rec_tomato_soup, rec_tomato_rice, rec_onion_omelette, rec_yogurt_flatbreads, rec_cheese_pasta_bake | ✓ | ✓ | 0 |
| flour, milk, egg, sugar, under 0.30 EUR | rec_pancakes, rec_banana_muffins, rec_rice_pudding, rec_yogurt_cake, rec_banana_bread, rec_oat_cookies, rec_yogurt_flatbreads, rec_apple_oat_muffins, rec_banana_porridge | ✓ | ✓ | 0 |
| banana, oats, honey, vegetarian | rec_banana_porridge, rec_overnight_oats, rec_banana_oat_pancakes, rec_banana_bread, rec_oat_cookies, rec_wholemeal_pancakes, rec_banana_muffins, rec_apple_oat_muffins | ✓ | ✓ | 0 |
| only rice | rec_tomato_rice, rec_rice_pudding | ✓ | ✓ | 0 |
| only salt (a staple) | (none) | ✓ | ✓ | 0 |
| flour, milk, banana + a food the graph does not know | rec_banana_porridge, rec_overnight_oats, rec_banana_oat_pancakes, rec_cheese_pasta_bake, rec_crepes, rec_banana_muffins, rec_banana_bread, rec_pancakes, rec_cheese_omelette, rec_rice_pudding, rec_yogurt_flatbreads, rec_oat_cookies, rec_wholemeal_pancakes, rec_yogurt_cake, rec_apple_oat_muffins | ✓ | ✓ | 0 |

## 2. Swaps are valid only where documented

Over every (recipe line, approved swap) pair (85): handled correctly **85/85**, invalid swaps wrongly accepted **0**, valid swaps wrongly rejected **0**. "Handled correctly" means the option is shown with the right "works here / not proven" flag and the API accepts it (200) exactly when its contexts overlap the dish, and refuses it (422) otherwise.

## 3. Scaling and arithmetic

80/80 checks pass: per-serving energy unchanged, totals and used-cost scale linearly, for 20 recipes x 4 serving counts.

## 4. Food rules never offer a product that breaks them

For each of 10 rules (milk, lactose, gluten, nuts, peanuts, egg, soy, fish, sesame, colourings) and each recipe, 1180 cost lines were checked: **0** offered products break the rule; 82 lines were left as "price unknown" because no product with label data fits (the safe failure mode).

## 5. Data quality (snapshot 2026-12-01)

| Measure | Value |
|---|---|
| Ingredients with a CIQUAL profile | 26/26 |
| Nutrient coverage across ingredients | kcal 100.0%, protein 100.0%, carbs 92.3%, fat 92.3%, sugars 92.3%, fiber 88.5%, saturated_fat 92.3%, salt 80.8% |
| Products with a French price / with 3 or more | 94/98 / 83/98 |
| Ingredients with no priced product | 0 |
| Price observations / stores | 881 / 173 |
| Age of each product's newest price (median / p90) | 51 / 297 days |
| Products whose newest price is within 180 days | 76.6% |
| Allergen or ingredient data present | 95.9% |
| Declared origin | 59.2% |
| Additives listed / with a colourant | 19.4% / 1.0% |
| Lactose-free label | 2.0% |
| Label energy differs from the CIQUAL profile by more than 25% | 22/82 products (26.8%) |
| Approved swaps, each with at least one source | 9, True (sources per swap: [3, 3, 3, 2, 1, 2, 2, 1, 1]) |

Gaps shown to users, not hidden: unpriced products (Levure chimique (ing_baking_powder), Levure Chimique en Poudre &quo (ing_baking_powder), Levure Chimique Nouara (ing_baking_powder), Emmental râpé (ing_emmental)), nutrients CIQUAL reports as "<x" or "traces" (8 examples, e.g. ing_flour_wheat:salt_g (< 0,13)), and origin and additives that most labels do not carry.

## Does the evaluation notice a broken app? (mutation check)

Two deliberate breakages, run by `python evaluation/mutation_check.py`: making the app's food-rule filter always say "fits" left **102** offered products that break a rule (instead of 0); making the expectations believe milk has no allergen made 1 of 25 result sets differ (24/25 exact instead of 25/25). An evaluation that cannot fail would be worthless, so this is checked, not assumed.

## Known limits of this evaluation

- The expectations come from the same seed the app uses, so they check **internal consistency**, not external truth.
- 25 queries and 20 recipes are a small sample. Ranking ties are broken by title, which is documented behaviour and not a preference.
- Nutrition is an ingredient-based estimate (CIQUAL), not a laboratory measurement; cooking changes are not modelled.
- Prices are crowd-sourced shelf observations from different stores and dates, not a live feed or a single basket.
