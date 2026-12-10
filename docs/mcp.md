# FoodGraph as an MCP server

`python -m backend.mcp_server` starts a [Model Context Protocol](https://modelcontextprotocol.io) server over stdio. It is how an AI assistant (for example in VS Code) can use the Relate graph as tools.

## What it exposes (read-only)

| Tool | What it answers |
|---|---|
| `graph_stats` | scope of the graph and the food rules that exist |
| `list_recipes` | the recipes |
| `find_ingredient(query)` | the canonical ingredient for a name or alias (English, French, Spanish), or an explicit "not in the graph" |
| `search_recipes(pantry, max_minutes, diet, avoid, max_cost_per_serving)` | recipes ranked by what you have, what is missing, which **documented swaps** could fill the gap |
| `get_recipe(recipe_id, servings, swaps, avoid)` | quantities scaled, nutrition per serving with completeness, cost (used part and whole packs) with price coverage, swap options with trade-offs and **source links**, warnings |
| `product_info(barcode_or_name)` | a real product: dated price and history, allergens, lactose-free label, additives with class, declared origin or "unknown", alternatives |
| `graph_neighborhood(node_id)` | the typed relationships around a node, which shows why an answer holds |
| `what_connects(a, b)` | every shortest chain of reviewed facts between two things (recipe, ingredient, product, allergen), as sentences; "no connection within 5 steps" is a real answer |
| `impact_of_source(source_id)` | what if a source were wrong: the approved swaps that would lose their only source and the recipes that would stop offering them (no id lists the sources) |

`avoid` accepts: milk, lactose, gluten, nuts, peanuts, egg, soybeans, fish, sesame-seeds, colourings.

## How it works and why you can trust the answers

- It calls the same API code **in-process** (no network), so the web app and the assistant can never disagree: the food rules, the "valid only where documented" swap rule, the scaling and the cost maths are not re-implemented.
- The server's instructions tell the model to answer only from tool results, to cite the sources the tools return, to say "unknown" when they do, and never to present the numbers as medical or allergy advice. A model can still misword a result; the numbers and sources it quotes come from the graph.
- It opens its **own temporary copy** of the seed graph (Relate allows one process per file), so it never clashes with the web API, and it deletes the copy on exit.

## What it does not do

- **No writes.** Suggesting and approving swaps needs a second user and an isolated workspace; a tool call cannot honestly provide that. Use the web app for it.
- **No live lookups.** Discovery of unseen foods (Wikidata, Open Food Facts) stays in the web app.
- **Not tested against a live model here.** The server is tested over the real stdio protocol with the official MCP Python client (`tests/test_mcp.py`: tool list, pantry search, a refused swap, a food rule, a product, a graph neighbourhood). Whether a given assistant chooses the tools well is not measured. The VS Code and Claude Code configuration files follow those clients' documented formats but were not run inside those applications by the author of this repository's tooling.

## Set-up

VS Code (GitHub Copilot, agent mode): `.vscode/mcp.json` is committed. Claude Code: `.mcp.json` at the repository root. Anything else: command `.venv/bin/python -m backend.mcp_server`, transport stdio, working directory the repository root. Requires `pip install -e '.[mcp]'` (Python 3.11+; the MCP SDK version 2 is used).
