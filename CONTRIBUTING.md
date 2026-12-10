# Contributing

Thanks for wanting to improve FoodGraph. The most useful contributions are **sourced swaps**, **new connectors**, **data-quality checks** and **tests**.

## Set up

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -e '.[dev,mcp,viz]'
python -m backend.graph.seed data/store/foodgraph.rl
(cd frontend && npm install)
pytest -q && (cd frontend && npx playwright test)      # everything should pass before you change anything
```

`foodgraph` serves the **built** web app from `backend/web`, which is committed so users need only Python. If you change anything in `frontend/`, run `(cd frontend && npm run build:web)` and commit `backend/web` with your change; CI fails if the two differ.

## Adding a swap (the most valuable contribution)

1. Find a page you **opened and read** (a university extension service, a food-science reference). Do not rely on a summary or search snippet.
2. Add the page to `data/seed/sources.json` (title, publisher, url, licence, the facts you used).
3. Add the swap to `data/seed/substitutions.json` with the quantity as the source states it, the **contexts** it is documented for, the trade-offs, and `"status": "approved"` only if the source supports it for those contexts. If the support is partial, add it under `contributions_fixture` instead so a reviewer decides.
4. Run `pytest -q` and `python evaluation/run_eval.py`; both must pass. Explain in the pull request what the source says, and what it does **not** say.

## Rules we keep

- Never invent a value; unknown stays unknown and the UI says so.
- Cypher only with `$parameters`; all Cypher in `backend/graph/adapter.py`.
- A change to calculations gets an invariant test (serving invariance, linearity, missing is not zero).
- If you change what the evaluation checks, derive the new expectation from the **rule**, not from the new output.
- Keep the app free of LLM calls; AI belongs in the optional MCP layer, outside the rules.

More in [docs/adapting.md](docs/adapting.md).
