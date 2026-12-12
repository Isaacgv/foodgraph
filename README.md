# FoodGraph: everything food, connected

**A knowledge graph of recipes, real supermarket products, dated prices, nutrition and sourced ingredient swaps, on an embedded Relate database, with a web app, an API and an MCP server for AI assistants. Every answer shows the evidence and the Cypher behind it.**

**Demo video (1:56):** [Watch on YouTube](https://youtu.be/CuM-dcV8Wws)

![Recipes ranked from your pantry](docs/images/02-recipes-from-pantry.png)

## Use case

**The problem.** Everyday food decisions mix facts that live in different places and carry different levels of trust: *What can I cook with what I have? What will it cost, in money and in packs I must buy? What can I swap, and who says it works for this dish? Is it safe for me (allergies, lactose, colourings)?* Recipe sites do not know the products on the shelf; price sites do not know recipes; swap advice is stated without saying *where* it works or *who* says so.

**What makes it different.** Most recipe tools filter invented data by ingredient names. Every fact in FoodGraph is real and traceable: products from Open Food Facts, dated prices from Open Prices, nutrition from Ciqual, and every swap is backed by a university extension source and reviewed before it is offered, only for the kinds of dish the source names.

**Which relationships matter.** The answers are *paths with context*, not rows:

| You ask                                          | The relationship that answers it                                                                                              |
| ------------------------------------------------ | ----------------------------------------------------------------------------------------------------------------------------- |
| Can I use banana instead of egg *in pancakes*? | `Ingredient → Swap → valid for → Kind of dish ← Recipe`: no shared context, no swap ("Not proven for this dish")        |
| Why trust this swap?                             | `Swap → supported by → Source` (publisher, page, link)                                                                    |
| What does it cost and where is the price from?   | `Product → Price → Store` (amount, date, shop); old prices are marked                                                     |
| Which product is safe for me?                    | `Ingredient → contains → Allergen ← declares ← Product` from the label; **no label data means not offered**          |
| Is community knowledge trusted?                  | `Suggestion → proposes → Swap` with a status; recommendations read only `approved`, and a different person must approve |

**Who it is for.** Households and students planning meals on a budget, people with allergies or lactose intolerance, and **developers** who want a working, tested example of a provenance-aware knowledge graph on an embedded graph database, with a data pipeline and an MCP server. The food data is a reference dataset; the pattern is reusable ([docs/adapting.md](docs/adapting.md)).

## How it uses Relate

- **Mode: single file.** The whole graph is one Relate file, [`data/store/foodgraph.rl`](data/store/foodgraph.rl), opened in-process by the API (`relate.connect(database=...)`). No server, no Docker, no keys.
- **Why this mode:**
  - **One file you can commit, copy and ship.** The repository contains the persistent store itself (1.3 MB); a fresh clone runs on it immediately.
  - **A private sandbox per visitor is just a file copy** (about 20 ms). Suggestions, discoveries and approvals go to that copy and *reset* deletes it, so a public demo cannot be corrupted by one user.
  - **Relate allows one process per file**, so tools that must look while the API runs (the Cypher console, the MCP server) open a **read-only copy** instead of fighting for the lock.
  - **Atomic publishing.** The data refresh builds a candidate file, tests it, and swaps it in with one `os.replace`; readers see the old file or the new one, never half of it.
  - *Why not the other modes:* **in memory** would rebuild and lose the reference data on every start and cannot be committed; **directory** mode spreads the graph over many files, which makes the copy-per-visitor and atomic swap much harder. We did not use in-memory mode (tests use temporary files).
- **What the graph models.** 1,497 nodes and 2,643 relationships:

```mermaid
flowchart TB
  Recipe -->|requires| Ingredient
  Product -->|is an instance of| Ingredient
  Ingredient -->|contains| Allergen
  Product -->|declares or may contain| Allergen
  Product -->|has price| Price["Dated price at a store"]
  Ingredient -->|has nutrition| Nutrition
  Ingredient -->|can be swapped by| Swap
  Recipe -->|is a| Dish["Kind of dish"]
  Swap -->|valid for| Dish
  Swap -->|supported by| Source
  Suggestion -->|proposes| Swap
  Review -->|decides| Suggestion
```

| Node kind         | Count | Node kind                      | Count   |
| ----------------- | ----- | ------------------------------ | ------- |
| Price observation | 881   | Product                        | 98      |
| Store             | 171   | Brand                          | 47      |
| Recipe line       | 121   | Ingredient + nutrition profile | 26 + 26 |
| Origin claim      | 58    | Recipe                         | 20      |
| Swap              | 11    | Kind of dish                   | 13      |
| Source            | 9     | Suggestion                     | 2       |
| Allergen (EU 14)  | 14    |                                |         |

- **What Relate does for us:** parameterised Cypher (pantry ranking, "which swaps are valid in this dish", provenance, price history, review state), the `ALL SHORTEST` path selector (*What connects them?*, below), provenance followed backwards (*What if a source were wrong?*), uniqueness constraints, a full-text index for ingredient names (with Lucene fuzzy terms as a last resort, so *bananna* suggests banana but *salmon* never becomes almond milk), `MERGE` for idempotent loading, and real transactions (approving a suggestion writes the review, the new status and the link together). All Cypher lives in one module, [`backend/graph/adapter.py`](backend/graph/adapter.py). **Graph for knowledge, Python for arithmetic:** unit conversion, scaling, nutrition and cost are deterministic, unit-tested code.

```mermaid
flowchart LR
  S1[CIQUAL nutrition] --> P
  S2[Open Food Facts products] --> P
  S3[Open Prices] --> P
  S4[Swaps from university pages] --> P
  P["Pipelines: fetch, normalise, validate, idempotent load"] --> G[("Relate graph<br/>1,497 nodes, 2,643 links<br/>every fact has a source")]
  G --> Q["Cypher: which recipes, which swaps, which products, which sources"]
  Q --> C["Python: units, scaling, nutrition, cost, food rules"]
  C --> W[Web app]
  C --> A[REST API]
  C --> M[MCP server for AI assistants]
```

A query the app really runs, answered through a shared context node:

```cypher
MATCH (r:Recipe {id: $recipe})-[:IN_CONTEXT]->(c:CulinaryContext)<-[:VALID_FOR]-(s:Substitution {status: 'approved'})
      <-[:HAS_SUBSTITUTION]-(:Ingredient {id: $ing})
MATCH (s)-[rep:REPLACEMENT]->(j:Ingredient)
RETURN s.id AS swap, c.name AS valid_because_dish_is, j.name AS use, rep.note AS how_much
```

**Read next: [How FoodGraph uses Relate](docs/using-relate.md)** (the patterns, every key query, what is done in Cypher and what is not).

## Setup and run

[![CI](https://github.com/Isaacgv/foodgraph/actions/workflows/ci.yml/badge.svg)](https://github.com/Isaacgv/foodgraph/actions/workflows/ci.yml)

Requirements: **Python 3.11+** and git. No Node, no API keys, no database server, no Docker: the Relate store and the built web app are both in the repository.

```bash
git clone https://github.com/Isaacgv/foodgraph.git && cd foodgraph
python3 -m venv .venv && source .venv/bin/activate
pip install -e '.[dev,mcp,viz]'                                         # app + tests + the optional MCP server
foodgraph                                                             # web app and API on http://localhost:8000 (Ctrl+C stops it)
```

**First result:** open [http://localhost:8000](http://localhost:8000) (or run `foodgraph --open`), then try it in five minutes:

| # | Do this | You should see |
|---|---|---|
| 1 | Press **Try: flour, milk and bananas**, open **Fluffy pancakes**, set 2 servings | recipes ranked by what you have, with what is missing; quantities scaled |
| 2 | Swap the egg | banana greyed out (*"Not proven for this dish"*), flax + water offered with its sources; nutrition and cost recalculated |
| 3 | Open **How Relate answered this**; then on **How it connects** write your own query in **Ask the graph in Cypher** | the real Cypher behind the page, with its parameters, rows and milliseconds; your own query as a table or a graph |
| 4 | **Suggest a swap**, then switch to **I am the reviewer** and **Approve** | the graph changes in one transaction and the new swap becomes selectable |
| 5 | In VS Code: **MCP: List Servers → foodgraph → Start**, ask *"Make the pancakes for 2 without eggs. What are the sources?"* | an assistant answering through the graph's tools and citing sources ([details](#use-it-from-vs-code-or-any-ai-assistant-mcp)) |

Or, without the web app, ask the graph directly:

```bash
python scripts/cypher.py --example 4        # which swaps are valid for pancakes
```

**Ask the graph in Cypher, inside the app.** On **How it connects**, write any read-only query (or start from 19 examples) and see the rows, or the nodes and relationships as a graph. It runs on your own sandbox, so the suggestions you approved are there; anything that would change the graph is refused, and it stops after 2 seconds and 200 rows.

![Your own Cypher in the app, shown as a graph](docs/images/16-cypher-console.png)

**What connects them?** On the same page, pick any two things (a recipe, an ingredient, an allergen) and Relate returns every shortest chain of facts between them with `ALL SHORTEST`, written as sentences: *"Fluffy pancakes uses 300 ml of Semi-skimmed milk contains the allergen Milk"*. Only reviewed facts count: banana and pancakes connect because both are batter dishes, not through the banana-for-pancakes suggestion still waiting for review; approve it in your sandbox and the chain gets one step shorter. Allergens and products may only be an end, so they cannot link unrelated things. Also `--example 18` and the MCP tool `what_connects`.

![What connects them: shortest chains between two things](docs/images/17-what-connects.png)

**What if a source were wrong?** Below it, pick one of the pages behind the swaps and the graph is walked backwards: which swaps would lose their *only* source, and which recipes would stop offering them. For the NDSU sheet hosted by Purdue, 3 of its 5 swaps have no other source and 7 recipes would lose one; every egg swap survives losing any single egg source. Nothing is changed, it only reads. Also `--example 19` and the MCP tool `impact_of_source`.

![What if a source were wrong: swaps that would lose their only source](docs/images/18-source-impact.png)

**Or from the terminal** (read-only, safe while the app runs):

```bash
python scripts/cypher.py --examples          # 19 ready-made Cypher queries on your copy of the store
python scripts/explore_graph.py --open       # draws a query result with Relate's own visualisation helper (relate.viz + neo4j-viz)
```

**Or with only the Relate CLI**, no Python and no app: the store is one file in the repository, so you can query it directly (tested with Relate CLI 1.5):

```bash
relate --read-only -d data/store/foodgraph.rl "MATCH (n) WITH count(n) AS nodes MATCH ()-[r]->() RETURN nodes, count(r) AS edges"
relate --read-only -d data/store/foodgraph.rl "MATCH (n) RETURN labels(n)[0] AS label, count(*) AS n ORDER BY n DESC"
relate --read-only -d data/store/foodgraph.rl "MATCH p = ALL SHORTEST (a:Ingredient {name:'Banana'})-[*..5]-(b:Recipe {title:'Fluffy pancakes'}) RETURN [n IN nodes(p) | coalesce(n.name, n.title, n.id)] AS chain"
```

The first returns 1,497 nodes and 2,643 relationships. The last finds one 3-hop chain, Banana → *Substitute egg with banana* → Pancakes → Fluffy pancakes, and it runs through a swap that is still **pending** review. That is why "What connects them?" in the app adds a filter to keep only reviewed facts: it shows five 4-step chains instead.

**Without cloning at all:** the Relate CLI can load the store from its GitHub URL into memory (nothing is kept), or serve it to an AI assistant through Relate's own read-only MCP server (`get_schema`, `read_cypher`):

```bash
relate --load https://raw.githubusercontent.com/Isaacgv/foodgraph/main/data/store/foodgraph.rl "MATCH (r:Recipe) RETURN r.title ORDER BY r.title"
claude mcp add foodgraph-graph -- relate serve --database :memory: --load https://raw.githubusercontent.com/Isaacgv/foodgraph/main/data/store/foodgraph.rl --read-only --mcp stdio
```

![Relate's own visualisation of the swap graph](docs/images/13-relate-viz.png)

*Above: the real graph around "egg": swaps, the dishes they are valid for, and their sources. Banana is linked only to cakes and quick breads, so pancakes get flax and not banana.*

It is one graph, and not only two-hop lookups. `--view journey` walks **seven hops** from a barcode to the universities behind a swap; `--view overview` draws the whole knowledge core (187 nodes, 434 relationships); `--view network` shows which ingredients are used together. Two graph-shaped questions run as Cypher: *"which single ingredient unlocks the most recipes?"* (`--example 13`) and *"which ingredients are used together most often?"* (`--example 14`).

|                                                                                                                                                          |                                                                                                                                                                         |
| -------------------------------------------------------------------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| ![Seven-hop journey](docs/images/14-relate-journey.png) **`--view journey`: product → ingredient → recipes → dish kind → swaps → sources.** | ![Overview of the knowledge core](docs/images/15-relate-overview.png) **`--view overview`: 187 nodes; the star is Open Food Facts, the source of 98 products; purple are allergens.** |

Port taken? `foodgraph --port 8300`. The API alone is at `/docs` on the same port. **Changing the web app?** That needs **Node 22+**: `(cd frontend && npm install)` then `./scripts/dev.sh` (API :8100 and a live-reloading UI on http://localhost:5180; `API_PORT`/`UI_PORT` change them), and `npm run build:web` to refresh the built copy in `backend/web`. The store is already in the repository; to rebuild it from the seed files: `python -m backend.graph.seed`.

Developed and tested on Linux. The core test suite also passed from a clean clone on Python 3.11, 3.12 and 3.13. The GitHub workflow runs on every push: pytest on Python 3.11 and 3.12, the TypeScript check, the Playwright tests and a check that the built web app is up to date. macOS and Windows are untested.

## Where the data lives

| What                                  | Path                                                  | Notes                                                                                       |
| ------------------------------------- | ----------------------------------------------------- | ------------------------------------------------------------------------------------------- |
| **The persistent Relate store** | [`data/store/foodgraph.rl`](data/store/foodgraph.rl) | committed, 1.3 MB, built from the files below; `tests/test_store.py` fails if it is stale |
| Seed files (human-edited)             | [`data/seed/`](data/seed)                            | ingredients, recipes, swaps with sources, source records                                    |
| Fetched data (generated)              | [`data/processed/`](data/processed)                  | products, price observations, nutrition (CSV, ODbL / Etalab)                                |
| Source manifest                       | [`data/manifest.json`](data/manifest.json)           | versions, retrieval dates, licences, checksums                                              |
| Per-visitor sandboxes                 | `.runtime/ws_*.rl`                                  | created on demand from the store, git-ignored, deleted on reset                             |
| Raw download cache                    | `data/raw/`                                         | git-ignored, rebuilt by the pipelines                                                       |

The API never modifies the committed store: it copies it at start and each visitor gets their own copy. Only `pipelines/refresh.py` replaces it, and only after its quality gates pass.

**The store is a plain Relate file.** Any Relate client can open it, without FoodGraph's code. With the [Relate CLI](https://relatedb.ai/docs/get-started/install/) (the store was built with Relate 1.4.0; this command was checked with CLI 1.5.0, and `--read-only` leaves the file byte-for-byte unchanged):

```bash
curl -sSfL https://relatedb.ai/install.sh | bash        # installs relate to ~/.local/bin and checks its signature
relate query --database data/store/foodgraph.rl --read-only --mode table \
  --param 'allergen="milk"' \
  'MATCH (r:Recipe)
   WHERE NOT EXISTS {
     MATCH (r)-[:REQUIRES]->(ri:RecipeIngredient)-[:REFERS_TO]->(:Ingredient)
           -[:CONTAINS_ALLERGEN]->(:Allergen {code: $allergen})
     WHERE coalesce(ri.optional, false) = false }
   RETURN r.title AS recipe ORDER BY recipe'
```

It returns the 5 of the 20 recipes that are safe for a milk allergy: *Garlic and olive oil pasta*, *Onion omelette*, *Spaghetti with tomato sauce*, *Tomato and onion soup* and *Tomato rice*. The allergen is a node, so the filter is a graph traversal, and ingredient lines marked optional do not count. Change `milk` to `egg` or `gluten` (`MATCH (a:Allergen) RETURN a.code` lists all 14 EU allergen codes). `tests/test_readme_query.py` runs this exact query, so the list above cannot go stale.

## Show it running

Not a mock-up: the app, the API and the MCP server all query a live Relate graph.

- **Demo video** (1:56, recorded from this app): [Watch on YouTube](https://youtu.be/CuM-dcV8Wws)
- **See the Cypher Relate ran for any answer:** on a recipe page open **How Relate answered this**. This is the real panel, with the parameters, rows and milliseconds:

![How Relate answered this](docs/images/12-how-relate-answered.png)

- **Query the store yourself, read-only** (real output from this repository):

```text
$ python scripts/cypher.py --example 4
# Which approved swaps for an egg are valid for pancakes? (context decides)
swap          valid_because_dish_is  use       how_much
------------  ---------------------  --------  --------------------------------
sub_egg_flax  Pancakes               Flaxseed  1 tablespoon ground flax per egg
sub_egg_flax  Pancakes               Water     3 tablespoons hot water per egg
(2 rows)

$ python scripts/cypher.py --example 5       # and banana? only valid for other dishes
swap            only_valid_for
--------------  -----------------------------------
sub_egg_banana  ["Cakes, muffins and quick breads"]
```

- **Run the checks:** `pytest -q` (131 tests, including Cypher examples, shortest paths, source impact, the README's Relate CLI query, review transactions and the MCP server over stdio) and `cd frontend && npx playwright test` (21 browser tests); `scripts/verify_clean_clone.sh --e2e` installs from scratch in a temporary copy and runs both.

## Why it is different

- **Swaps that know where they work.** "Banana instead of egg" is documented for cakes and muffins, so FoodGraph offers it for banana bread and says *"Not proven for this dish"* for pancakes. Each swap carries its trade-offs and the university pages it comes from.
- **Safe by default for allergies and lactose.** Turn on a food rule and it flags recipes *and* only offers products whose label fits. A product with **no label data is never offered**: unknown is not safe.
- **Honest numbers.** Nutrition, cost (what you use *and* the whole packs you buy) and prices show their coverage: *"5 of 7 prices known"*. Missing values are never counted as zero, and old prices are marked.
- **Knowledge people can improve, with a check.** Anyone can suggest a swap with a source; a different person reviews it; only approved swaps are ever used.
- **Explainable.** Every answer can show the graph path behind it and the real Cypher that produced it.
- **One engine, three ways in:** a web app, a REST API, and an **MCP server**.

## Why a graph, not SQL joins

SQL can answer all of this. The difference is how far the query is from the question.

**"Which egg swaps are valid for pancakes?"** In Cypher the query has the shape of the question: the swap and the recipe meet at the same kind of dish.

```cypher
MATCH (r:Recipe {id: $recipe})-[:IN_CONTEXT]->(c:CulinaryContext)<-[:VALID_FOR]-(s:Substitution {status: 'approved'})
      <-[:HAS_SUBSTITUTION]-(:Ingredient {id: $ing})
MATCH (s)-[rep:REPLACEMENT]->(j:Ingredient)
RETURN s.id AS swap, c.name AS valid_because_dish_is, j.name AS use, rep.note AS how_much
ORDER BY swap, rep.idx
```

With the same facts in tables, every arrow becomes a link table and a join:

```sql
SELECT s.id AS swap, c.name AS valid_because_dish_is, j.name AS use, rep.note AS how_much
FROM recipe r
JOIN recipe_context rc          ON rc.recipe_id = r.id
JOIN culinary_context c         ON c.id = rc.context_id
JOIN substitution_context sc    ON sc.context_id = c.id
JOIN substitution s             ON s.id = sc.substitution_id AND s.status = 'approved'
JOIN ingredient_substitution x  ON x.substitution_id = s.id AND x.ingredient_id = :ing
JOIN replacement rep            ON rep.substitution_id = s.id
JOIN ingredient j               ON j.id = rep.ingredient_id
WHERE r.id = :recipe
ORDER BY swap, rep.idx
```

Both return the same five rows (flax + water, and water + oil + baking powder; banana is not among them). This is checked, not illustrated: `tests/test_graph_vs_sql.py` copies the graph into SQLite, runs the two queries above exactly as written here, and requires identical results.

It gets wider from there:

- **"What connects them?"** is one `ALL SHORTEST` pattern over ten relationship types, skipping unreviewed nodes during the search. In SQL it is a recursive query over a union of ten link tables, with your own cycle check and your own code to keep every tie for shortest.
- **"What if a source were wrong?"** is one walk from a source back to swaps and recipes, with a count of the other sources on the way. In SQL it is a chain of joins through the link tables plus a subquery per swap to count its other sources.
- **A new kind of link** (say, a product *replaces* another) is a new relationship type added to one list in Cypher; in SQL it is a new table, and a new arm in every union that should follow it.
- **Unknown stays unknown.** A product with no allergen data has no `DECLARES_ALLERGEN` edge, so "declares milk" and "no data" can never be confused with a `NULL` in a column.

## Tour

|                                                                                                                                                           |                                                                                                                         |
| --------------------------------------------------------------------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------- |
| ![Recipe workspace](docs/images/03-recipe-recalculated.png) **Change servings or swap an ingredient and everything recalculates.**                  | ![Swaps with evidence](docs/images/04-swaps-with-evidence.png) **Only sourced swaps are offered for each dish.**  |
| ![Food rules](docs/images/05-food-rules-and-prices.png) **Food rules flag the recipe and filter products; unknown prices stay unknown.**            | ![Graph path](docs/images/06-graph-path.png) **The graph path: recipe, ingredients, the swap and its sources.**   |
| ![Price history](docs/images/07-product-price-history.png) **Real products with dated prices, allergens, lactose label and additives.**             | ![Review](docs/images/08-community-review.png) **Suggest a swap, then a reviewer approves it with a reason.**     |
| ![Add a food](docs/images/10-add-a-food.png) **A food the graph does not know is looked up in public sources; nothing is added until you confirm.** | ![How it works](docs/images/09-how-it-works.png) **An interactive block diagram of how data flows into answers.** |

Also mobile-first:

<img src="docs/images/11-mobile-recipe.png" alt="Mobile recipe view" width="260">

## Use your own data, in production

The recipes, ingredients, products and swaps here are a **reference dataset**. Replace them with yours: edit four JSON files, point the product connector at your region or source, rebuild, and the app, API, MCP server and tests all follow. A **blue/green refresh pipeline** (`pipelines/refresh.py`) fetches fresh data, builds a candidate graph, runs quality gates plus the evaluation, and publishes it atomically only if everything passes; a failed run changes nothing.

**Read next: [Bring your own data and keep it fed](docs/bring-your-own-data.md)** (file formats, adding swaps with sources, another product/price source, scheduling, deployment notes, what you must decide for real production).

## Use it from VS Code or any AI assistant (MCP)

FoodGraph is also a **read-only MCP server**. In VS Code (GitHub Copilot, agent mode) open the folder, run **MCP: List Servers → foodgraph → Start** (`.vscode/mcp.json` is included), and ask: *"I have flour, milk and bananas and I avoid lactose. What can I cook?"* or *"Make the pancakes for 2 without eggs. What changes, and what are the sources?"* The assistant calls the graph's tools and has to cite the sources they return. For Claude Code use `.mcp.json` (included) or any MCP client with `.venv/bin/python -m backend.mcp_server` over stdio. If the server does not appear, you probably opened a different folder: open the repository folder itself, or add the server to your user configuration with absolute paths. Details: [docs/mcp.md](docs/mcp.md).

## Adapt it or extend it

The design is a reusable pattern (things and their real instances, dated observations, alternatives valid only in a context, a review loop, "unknown is not safe", deterministic calculations, one engine for people and assistants). **[docs/adapting.md](docs/adapting.md)** has the code map, recipes for common changes (add a food rule, an MCP tool, a UI view, a data gate) and the conventions worth keeping. Contributions are welcome: see [CONTRIBUTING.md](CONTRIBUTING.md).

## Next steps: help us improve it

FoodGraph is open, and the most useful help is concrete. The full list, with where to start in the code, is in **[docs/roadmap.md](docs/roadmap.md)**. A few good first contributions:

- **More sourced swaps** (for example plant drinks for milk, which has no source yet): read a reliable page, add it to `data/seed/`, the tests and evaluation tell you if the rule still holds ([CONTRIBUTING.md](CONTRIBUTING.md)).
- **More recipes and ingredients**, or a **connector for another country or price source** (same CSV columns, see [bring-your-own-data.md](docs/bring-your-own-data.md)).
- **Barcode scanning with the camera** (today barcodes are typed or pasted).
- **Real accounts and a shared graph** with separate contributors and reviewers, and an experiment moving the adapter to a networked Neo4j.
- **More tools for AI assistants** (shopping list, weekly plan) and CI on macOS and Windows.

## Quality evidence

Reproducible with `python evaluation/run_eval.py` ([docs/evaluation.md](docs/evaluation.md)): 25 pantry queries all return the hand-derived ranking with 0 filter violations and correct explanations; all 85 recipe-line × swap pairs follow the "valid only where documented" rule; 80/80 scaling checks hold; across 1,180 cost lines and 10 food rules, **0 offered products break a rule**. `python evaluation/mutation_check.py` shows the evaluation fails when the app is deliberately broken. Plus browser tests, accessibility scans and a mobile check. These check the software against its own rules, not culinary quality.

## Honest limits

- The reference dataset is small (20 recipes, 26 ingredients, 98 products, 881 price observations, 9 sourced swaps); it shows the engine, it is not a recipe corpus or a price comparison.
- Nutrition and prices are estimates from public, partly crowd-sourced data (CIQUAL, Open Food Facts, Open Prices); Open Food Facts can be wrong and the app flags disagreements. Prices are a snapshot, not a live feed: the footer of every page says when the data was fetched and how recent the prices are (read from the graph), and each price shows its own date. `pipelines/refresh.py` fetches newer ones. **Not medical or allergy advice; always read the package.**
- The "reviewer" is a second user inside the same sandbox so one person can try both roles; real accounts are future work ([docs/bring-your-own-data.md](docs/bring-your-own-data.md) lists what production needs).
- No LLM runs inside the app; no barcode camera (barcodes are typed or pasted); no hosted instance.

## Documentation

|                                                                                |                                                                |
| ------------------------------------------------------------------------------ | -------------------------------------------------------------- |
| [docs/using-relate.md](docs/using-relate.md)                                    | the graph model, how Relate is used, the key queries           |
| [docs/bring-your-own-data.md](docs/bring-your-own-data.md)                      | your data, new sources, the refresh pipeline, production notes |
| [docs/adapting.md](docs/adapting.md)                                            | reuse the pattern, code map, how to change things              |
| [docs/mcp.md](docs/mcp.md)                                                      | the MCP server for VS Code and other assistants                |
| [docs/architecture.md](docs/architecture.md)                                    | components and the rules the code enforces                     |
| [docs/evaluation.md](docs/evaluation.md)                                        | measured quality and data coverage                             |
| [docs/roadmap.md](docs/roadmap.md)                                              | what is not done yet and where help is welcome                 |
| [DATA_LICENSES.md](DATA_LICENSES.md) · [data/manifest.json](data/manifest.json) | sources, licences (ODbL share-alike), checksums                |

## Credits and licence

Data: Open Food Facts and Open Prices (ODbL, © contributors), CIQUAL 2025 (Anses, Licence Ouverte 2.0), Wikidata (CC0); swap facts from the university extension pages cited on each swap. Built on **Relate** (`relate-db`), FastAPI, React and the MCP SDK.
