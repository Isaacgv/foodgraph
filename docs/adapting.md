# Adapt and extend FoodGraph

Two audiences: you want to **apply the pattern to another domain**, or you want to **change the code**. Both start from the same idea.

## The reusable pattern

FoodGraph is a small example of a general design:

1. **Things and the real products/offers that instantiate them** (`Ingredient` ← `Product`), so a generic idea and its concrete, priced versions stay separate.
2. **Observations as nodes with a date and a source** (`PriceObservation` at a `Store`), never a single mutable number.
3. **Alternatives that are valid only in a context** (`Substitution -VALID_FOR-> CulinaryContext`, `-SUPPORTED_BY-> Source`), so "you can swap X for Y" always comes with *where it works* and *who says so*.
4. **A review workflow** (`Contribution -PROPOSES->`, `Review -REVIEWS->`, a status the recommendation queries filter on), so community knowledge is visible but unused until a different person approves it.
5. **"Unknown is not safe" rules** applied where a wrong guess hurts (allergens: a product with no label data is never offered).
6. **Deterministic calculations next to the graph**, tested against invariants, so no number comes from a model.
7. **The same engine behind a web app and an MCP server**, so people and AI assistants see identical answers.

Ideas where the same shape fits (not built here, just the mapping): compatible spare parts and the machine models they are valid for; generic medicines and the conditions or doses they are documented for *(a domain where unreviewed claims are dangerous, so the review and "unknown is not safe" rules matter most)*; software packages and the runtimes a replacement is valid for; lesson plans and the curriculum levels they are valid for.

| Generic part (keep) | Food-specific part (replace) |
|---|---|
| contexts, swaps with sources and status, review flow, observation nodes, the adapter, sessions, API shape, MCP server, evaluation harness | CIQUAL nutrition, Open Food Facts/Open Prices connectors, unit conversion by density and piece weight, allergen and additive rules, recipe scaling |

To start a new domain: copy the repository, rename the node labels in `backend/graph/seed.py` and `adapter.py`, replace the seed JSON (see [bring-your-own-data.md](bring-your-own-data.md)), keep `evaluation/run_eval.py` and rewrite its expectations from your seed.

## Code map

| Path | What it does |
|---|---|
| `backend/graph/adapter.py` | **the only module that queries Relate**; all Cypher is here, parameterised |
| `backend/graph/seed.py` | builds the graph from `data/seed` and `data/processed`; idempotent |
| `backend/calculations/engine.py` | scaling, unit conversion, nutrition totals with coverage, cost (used vs whole packs); pure functions, no I/O |
| `backend/api.py` | FastAPI endpoints, food rules (`product_fits`), swap context checks, discovery, contributions and reviews |
| `backend/providers.py` | discovery connectors (CIQUAL index, Wikidata, Open Food Facts, Open Prices) with timeouts and explicit failure states |
| `backend/sessions.py` | isolated workspaces (one copy of the graph per visitor) and signed tokens |
| `backend/mcp_server.py` | the read-only MCP server (reuses the API in-process) |
| `pipelines/` | `fetch_products.py`, `ciqual.py`, `ciqual_index.py`, `manifest.py`, `refresh.py` |
| `evaluation/` | `run_eval.py` (25 queries, swaps, scaling, food rules) and `data_quality.py` |
| `frontend/src` | React + TypeScript UI: `views/`, `components/`, `api.ts` (typed client) |
| `tests/`, `frontend/e2e/` | pytest (calculations, API, isolation, review, discovery, MCP over stdio, evaluation) and Playwright (journey, accessibility, mobile) |

## Recipes for common changes

**Add a food rule** (for example "no pork"): add the allergen/diet tag to the ingredients that have it in `ingredients.json`; add the rule id to `RULES`/`ALLERGEN_RULES` in `backend/api.py` and to `FOOD_RULES` in `frontend/src/ui.ts`. `product_fits` already treats unknown label data as unsafe. Add a case to `tests/test_api.py`.

**Add a new kind of swap quantity**: `calculations/engine.py::apply_substitution` handles `ml_per_unit` and `volume_ratio`; add your branch there, and a unit test in `tests/test_calculations.py` (the spec examples are the pattern: 100 g flour + 250 ml milk + 1 egg = 632 kcal).

**Add an MCP tool**: write a function in `backend/mcp_server.py` decorated with `@mcp.tool()` that calls an existing API endpoint through `_call(...)`, return a compact dict that includes sources and the unknowns, and add a case to `tests/test_mcp.py`. Keep it read-only.

**Add a UI view**: create `frontend/src/views/Thing.tsx`, register it in `App.tsx` (`View` type, `TABS`, the route switch), add a typed call in `api.ts`, add a Playwright test and check the accessibility scan (`frontend/e2e/journey.spec.ts` has the pattern).

**Add a data gate to the refresh**: edit `gates()` in `pipelines/refresh.py` and the matching test in `tests/test_refresh.py`.

## Conventions worth keeping

- Never invent a value. If a source does not say it, the field stays null and the UI says "unknown".
- Every approved swap cites a page someone actually read; the status field is the only thing recommendation queries trust.
- Cypher only with `$parameters`; labels and relationship types only from fixed code.
- A new calculation gets an invariant test (serving invariance, linearity, missing is not zero), not just an example.
- If you change behaviour the evaluation checks, change the expectation **from the rule**, not from the new output.

## Running everything

```bash
pytest -q                                   # 131 tests, about 35 s
(cd frontend && npx playwright test)        # browser journey, accessibility, mobile (needs Google Chrome)
python evaluation/run_eval.py               # regenerates docs/evaluation.md
scripts/verify_clean_clone.sh --e2e         # installs from scratch in a temp copy and runs both
```
