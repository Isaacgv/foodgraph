# Architecture

```mermaid
flowchart LR
  B[Browser: React + TypeScript, mobile-first] --> A[FastAPI: /v1 API]
  A --> T[One graph thread] --> G[(Relate graph: one .rl file per visitor workspace)]
  A --> C[Deterministic calculations: units, scaling, nutrition, cost]
  A -.discovery only.-> P[CIQUAL index offline · Wikidata · Open Food Facts · Open Prices]
  S[pipelines/: CIQUAL, Open Food Facts, Open Prices, curated seed] --> G
```

**Knowledge lives in Relate; arithmetic lives in Python.** Cypher answers "which recipes match this pantry", "which substitutions are approved for this context", "which products are instances of this ingredient and what do their dated prices say", and "what is next to this node". The calculation module then converts units, scales servings, sums nutrients and costs. No LLM is used anywhere.

## Graph model (as built)

`Recipe -REQUIRES-> RecipeIngredient -REFERS_TO-> Ingredient`, `Recipe/RecipeIngredient -IN_CONTEXT-> CulinaryContext`,
`Product -INSTANCE_OF-> Ingredient`, `Ingredient -HAS_PROFILE-> NutritionProfile -SUPPORTED_BY-> Source`,
`Product -HAS_PRICE-> PriceObservation -OBSERVED_AT-> Store`, `Product -HAS_BRAND-> Brand`, `Product -HAS_ORIGIN_CLAIM-> OriginClaim`,
`Ingredient -HAS_SUBSTITUTION-> Substitution -REPLACEMENT{ml_per_unit | volume_ratio}-> Ingredient`, `Substitution -VALID_FOR-> CulinaryContext`, `Substitution -SUPPORTED_BY-> Source`,
`Contribution -PROPOSES-> Substitution`, `Review -REVIEWS-> Contribution`, `Ingredient -HAS_IDENTITY-> ExternalIdentity` (discovered foods).
Reified nodes carry context and provenance: a substitution is valid only for listed contexts, a price is an observation with a date and a store, a contribution has revisions and reviews. `CONTAINS` (ingredients of a product) is **not** modelled, so a product that contains milk is never mistaken for a replacement of milk.

Seed size: 1,497 nodes, 2,643 relationships (98 products, 881 price observations, 26 ingredients with CIQUAL profiles, 20 recipes, 9 approved substitutions, 2 demo-fixture proposals, the 14 EU allergens).

## MCP server

`backend/mcp_server.py` exposes the same engines as read-only MCP tools for assistants such as VS Code's agent mode ([mcp.md](mcp.md)). It reuses the API in-process rather than duplicating any rule.

## Rules the code enforces

- **Unknown is not zero.** Missing nutrients and prices are reported with coverage ("partial 6/7 priced"); totals are lower bounds.
- **No density, no conversion.** A millilitre line is converted to grams only with the ingredient's own density; otherwise it is flagged.
- **Consumed vs checkout cost.** Used part of each pack vs whole packs to buy; prices are the median of the six most recent French observations, with date range and stores.
- **A substitute is valid only for its documented contexts.** Banana-for-egg is documented for cakes and muffins, so it is refused for pancakes (HTTP 422) until a reviewer approves a proposal with evidence.
- **Food rules are enforced on products, not just recipes.** Allergens, lactose and colourings remove products whose label conflicts; a product with no label data is never offered; the generic ingredient counts too (a butter whose label forgot milk is still butter). When nothing fits, the price is reported as unknown.
- **Pending is not used.** Contributions are dashed in the graph and excluded from recommendations until approved by a different user (no self-approval).
- **Discovery never invents.** Unseen foods come from CIQUAL (offline index), identity from Wikidata, products from Open Food Facts; the user confirms a server-issued candidate; a failed provider is reported as failed, not as "no match"; a manual draft keeps every unknown null.
- **Isolation.** Each visitor gets a copy of the seed (about 20 ms). Writes, discoveries and contributions stay in that copy; reset recreates it. Tokens are HMAC-signed.

## Limits stated honestly
- The reviewer is a second user id **inside the same workspace**, so one person can play both roles in a demo. A real deployment needs separate accounts.
- Substitution ratios use US household measures from the cited pages, converted with assumed densities (flagged). 5 approved substitutions is a deliberately small, fully sourced set.
- Prices are crowd-sourced shelf observations, not a live feed; recipes have 7 entries; no photographs (licences), emoji instead.
- Measured on the seeded graph (local, TestClient): p95 ≈ 26 ms for pantry search, 8 ms for calculation, 8 ms for a graph neighbourhood; workspace creation ≈ 20 ms. Not measured: public hosting, cold starts, concurrency.
