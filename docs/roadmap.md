# Roadmap: where help is welcome

Honest status: the core (graph, engine, web app, API, MCP server, pipelines, tests) works; what follows is what is **not** done, ordered by how useful it would be. "Start here" says which files to read first. Open an issue before large changes.

## Data (no code needed for the first two)

| Idea | Why | Start here | Size |
|---|---|---|---|
| **More sourced swaps** (plant drinks for milk, yogurt for oil, honey in baking, egg replacements for savoury dishes) | 9 approved swaps is still the biggest gap; milk → oat/almond is only a pending demo suggestion because none of the sources read covers it | [CONTRIBUTING.md](../CONTRIBUTING.md), `data/seed/substitutions.json` | small |
| **More recipes and ingredients**, in other cuisines | 20 recipes and 26 ingredients is a reference set | `data/seed/recipes.json`, `ingredients.json` | small |
| **Sourced densities and piece weights** | today they are flagged assumptions (for example 1 egg = 58 g) | `ingredients.json` (`g_per_ml`, `unit_g`) | small |
| **Another market**: other country, currency, stores | prices are France/EUR only | `pipelines/fetch_products.py` (`french_prices`) | medium |
| **More nutrients and cooking yields** | cooking changes are not modelled; some CIQUAL values are "<x" | `pipelines/ciqual.py`, `calculations/engine.py` | medium |

## Features

| Idea | Why | Start here | Size |
|---|---|---|---|
| **Barcode scanning with the camera** | barcodes are typed or pasted; the browser `BarcodeDetector` API can read them where supported | `frontend/src/views/Discover.tsx`, `Products.tsx` | medium |
| **Shopping list and weekly plan** | natural next step after cost and pantry | new view + `calculations/engine.py` (sum packs across recipes) | medium |
| **Documented origin map** (never inferred from national statistics) | origin is declared on 59% of products | `OriginClaim` nodes, `frontend/src/components/` | medium |
| **Environmental indicators** (AGRIBALYSE) | a requested P2 data source | `pipelines/` + a new profile node | medium |
| **UI in other languages** | English only today | `frontend/src` strings | medium |
| **Receipt OCR, pantry expiry** | listed as future work | new service | large |

## Platform

| Idea | Why | Start here | Size |
|---|---|---|---|
| **Real accounts, roles and a shared writable graph** | the demo's "reviewer" is a second user in the same sandbox | `backend/sessions.py`, `api.py` | large |
| **Run on a networked Neo4j** (experiment) | one writer per file limits traffic; all Cypher is in one module so the change is local, but Cypher differences were not checked | `backend/graph/adapter.py` | large |
| **Write tools for the MCP server**, behind authentication | today it is read-only on purpose | `backend/mcp_server.py` | medium |
| **CI on macOS and Windows**, a published container image | only Linux was tested; the workflow has not run on GitHub yet | `.github/workflows/ci.yml` | small |
| **Scheduler and alerting for the refresh** | the pipeline exists; scheduling is left to cron | `pipelines/refresh.py` | small |
| **Scale test** with tens of thousands of products | the seed has 98; a small spike with 2,000 products ran fine, nothing larger was measured | `backend/graph/seed.py` | medium |

## Quality

- A **second, independent evaluation** (people reviewing recommendations) in addition to the rule-based one in `evaluation/`.
- A **manual accessibility audit** (screen readers, keyboard-only); today only automated scans run.
- **Adversarial tests** for the MCP server (prompt injection in tool results, very long inputs).

## How to pick something up

1. Fork, run `pytest -q` and the browser tests so you start green.
2. Make the change, add or update a test (for data, run `python evaluation/run_eval.py`).
3. In the pull request say what a source says and what it does **not** say, and which rule you kept (never invent a value; unknown stays unknown).
