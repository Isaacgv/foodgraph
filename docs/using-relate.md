# How FoodGraph uses the graph database (Relate)

FoodGraph keeps all of its knowledge in a **Relate** graph (`relate-db`, an embedded graph database that speaks Cypher). There is no database server to install: a graph is **one file** (`.rl`) opened by your own process. This page shows exactly how it is used, so you can reuse the patterns.

> Every query below is a real one from this project. `scripts/cypher.py` runs them (`python scripts/cypher.py --examples`), the app's **Ask the graph in Cypher** console offers them as examples, and `tests/test_cypher_examples.py` fails if one stops working, so this page cannot silently go stale.

## 0. Which Relate mode, and why

Relate can run in memory, as a directory or as a single file. FoodGraph uses a **single file**, committed in the repository at [`data/store/foodgraph.rl`](../data/store/foodgraph.rl) (1.3 MB):

- one file is easy to commit, copy, back up and ship, so a fresh clone runs on the real store immediately;
- a **per-visitor sandbox is a file copy** (about 20 ms) and *reset* is deleting it;
- Relate allows **one process per file**, so tools that look while the API runs open a **read-only copy**;
- the refresh pipeline publishes a new graph with one atomic `os.replace` of the file.

In-memory would lose the reference data on every start and cannot be committed; directory mode spreads the graph over many files, which makes copy-per-visitor and the atomic swap much harder. This project did not use in-memory mode (its tests use temporary files).

## 1. The model in one picture

```mermaid
graph LR
  R[Recipe] -->|REQUIRES| RI[RecipeIngredient] -->|REFERS_TO| I[Ingredient]
  R -->|IN_CONTEXT| C[CulinaryContext]
  P[Product] -->|INSTANCE_OF| I
  I -->|CONTAINS_ALLERGEN| A[Allergen]
  P -->|DECLARES_ALLERGEN / MAY_CONTAIN| A
  P -->|HAS_PRICE| O[PriceObservation] -->|OBSERVED_AT| S[Store]
  I -->|HAS_PROFILE| N[NutritionProfile]
  I -->|HAS_SUBSTITUTION| X[Substitution] -->|REPLACEMENT| J[Ingredient]
  X -->|VALID_FOR| C
  X -->|SUPPORTED_BY| E[Source]
  Q[Contribution] -->|PROPOSES| X
  V[Review] -->|REVIEWS| Q
```

Things that need **context, a date, a source or a status** are nodes, not properties: a *price observation* (amount, date, store), a *substitution* (valid only for some dishes, with sources and a status: `approved`, `pending`, `rejected`), a *recipe line* (amount, unit, how it is prepared). That is what lets the app answer *why* ("valid for pancakes because…") and not only *what*.

`Product -INSTANCE_OF-> Ingredient` is deliberately separate from "contains": a product that contains milk is not a replacement for milk.

## 1b. Modelling decisions (and the trade-offs)

- **Reify when a fact needs context, time, provenance or a status.** "Egg can be replaced by flax" is a `Substitution` *node*, not a single edge: an edge cannot hold several valid dishes, several sources, a status and a review history, and the question *"valid for this dish?"* becomes a plain traversal through a shared node. The same for a price: `PriceObservation` is a node (amount, date) linked to a `Store`, so freshness and provenance are queryable.
- **Shared context nodes as the join.** `CulinaryContext` ("Pancakes", "Cakes, muffins and quick breads") is linked from recipes and from swaps; the rule "a swap applies only where the dish shares its context" is one pattern match.
- **`INSTANCE_OF`, not `CONTAINS`, between a product and an ingredient.** A product that contains milk is not a substitute for milk; keeping the relationships apart avoids that mistake.
- **Status instead of deletion.** `pending / approved / rejected` on `Substitution` and `Contribution`, plus `Review` nodes, keep an audit trail and let one filter (`status = 'approved'`) gate everything the recommendations use.
- **Stable keys.** Every node has a unique `id` (products: the barcode), enforced by constraints, so every load is `MERGE`-idempotent.
- **Allergens are nodes.** The 14 allergens EU labels must declare are `Allergen` nodes: `Ingredient -CONTAINS_ALLERGEN->`, `Product -DECLARES_ALLERGEN->` and `-MAY_CONTAIN->` ("may contain traces"). The recipe filter is a traversal (`NOT EXISTS { (r)-[:REQUIRES]->()-[:REFERS_TO]->()-[:CONTAINS_ALLERGEN]->(a) }`), and questions like "what shares an allergen with butter?" or "which flax products may contain gluten?" are one pattern (examples 16 and 17). Tags outside the 14 that a label carries stay as declared text on the product. The lists are also kept as properties, written from the same data, because the per-product rule check reads a whole product at once; a test checks that lists and relationships agree.
- **Honest simplification:** diets (`vegan`, `vegetarian`) are still list properties on `Ingredient`, filtered in Python.
- **What the graph does not do here:** most traversals are 1-4 hops; there are no graph algorithms (no PageRank or community detection) and no vector embeddings. "Hybrid" retrieval means full-text over names and aliases, exact matches and typed traversal; adding embeddings for fuzzy matching would be a natural next step.

## 2. Open, read, write (Python)

```python
import relate

conn = relate.connect(database="data/store/foodgraph.rl")            # embedded: opens (or creates) the file
rows = conn.execute("MATCH (i:Ingredient {id: $id}) RETURN i.name AS name", {"id": "ing_egg"}).fetchall()   # parameters, always
conn.close()

ro = relate.connect(database="copy.rl", read_only=True)            # a read-only handle: writes are refused
```

The rules we follow (all in [`backend/graph/adapter.py`](../backend/graph/adapter.py), the **only** module that talks to Relate):

- **Parameters, never string-building.** Values go in `$params`. Labels and relationship types cannot be parameters in Cypher, so they come only from fixed code, never from users.
- **One process per file.** A second process opening the same `.rl` gets `storage locked`. So the API opens each file once, and tools that need to look from another process (`scripts/cypher.py`, the MCP server) open a **copy**; the in-app console runs inside the API, on the same connection (see section 6).
- **Connections are thread-affine.** The API runs *all* graph work on one dedicated thread (`ThreadPoolExecutor(max_workers=1)`) and keeps its endpoints `async`.
- **Transactions.** Multi-statement writes use `conn.autocommit = False`, then `commit()`; on any error `rollback()`. Approving a suggestion writes the review, the new status and the link in **one** transaction.
- **Idempotent loading.** Everything is `MERGE` on a stable id with a `UNIQUE` constraint, so re-running a seed or a pipeline never duplicates.

```cypher
CREATE CONSTRAINT ingredient_id IF NOT EXISTS FOR (n:Ingredient) REQUIRE n.id IS UNIQUE;
CREATE FULLTEXT INDEX ingredient_search IF NOT EXISTS FOR (n:Ingredient) ON EACH [n.name, n.aliases];
MERGE (n:Ingredient {id: $id}) SET n.name = $name, n.aliases = $aliases;
```

## 3. The queries that make the app work

**Which recipes can I cook?** Rank by how much of each recipe you already have, and say what is missing:

```cypher
MATCH (r:Recipe)-[:REQUIRES]->(ri:RecipeIngredient)-[:REFERS_TO]->(i:Ingredient)
WHERE coalesce(ri.optional, false) = false
WITH r, collect(DISTINCT i.id) AS required
WITH r, required, [x IN required WHERE x IN $pantry_ids] AS matched
WHERE size(matched) > 0
RETURN r.title AS recipe, toFloat(size(matched)) / size(required) AS coverage,
       [x IN required WHERE NOT x IN $pantry_ids] AS missing
ORDER BY coverage DESC, size(missing) ASC
```

**Which swaps are valid for *this* dish?** The graph decides, through the shared context node (this is why banana-for-egg is refused for pancakes but offered for banana bread):

```cypher
MATCH (r:Recipe {id: $recipe})-[:IN_CONTEXT]->(c:CulinaryContext)<-[:VALID_FOR]-(s:Substitution {status: 'approved'})
      <-[:HAS_SUBSTITUTION]-(:Ingredient {id: $ing})
MATCH (s)-[rep:REPLACEMENT]->(j:Ingredient)
RETURN s.id AS swap, c.name AS valid_because_dish_is, j.name AS use, rep.note AS how_much
```

**Why does it hold? Which sources?**

```cypher
MATCH (s:Substitution {id: $swap})-[:SUPPORTED_BY]->(e:Source) RETURN e.publisher, e.title, e.url
```

**What does it cost, and how fresh is the price?** Products that are instances of an ingredient, with dated observations and stores:

```cypher
MATCH (p:Product)-[:HAS_PRICE]->(o:PriceObservation)-[:OBSERVED_AT]->(s:Store)
WHERE p.barcode IN $codes
RETURN p.barcode, o.amount, o.observed_at, s.name ORDER BY o.observed_at DESC
```

**Pending is not approved.** A suggestion is a `Contribution -PROPOSES-> Substitution {status:'pending'}`. Every recommendation query filters `status = 'approved'`, so pending knowledge is visible in the graph (dashed) but never used until a different user approves it.

**Full text + exact match for typed names:**

```cypher
CALL db.index.fulltext.queryNodes('ingredient_search', $q) YIELD node, score RETURN node.id, node.name, score ORDER BY score DESC LIMIT 6
```

**Typos, as a last resort.** If neither an exact name nor the full-text search finds anything, the same index is queried again with Lucene fuzzy terms (`bananna~1`). The edit distance is 1 for words under 8 letters and 2 for longer ones: with 2 everywhere, `salmon~2` matched *almond* milk, which is the wrong answer to give someone with a nut allergy. These matches come back as `spelling` and are only ever suggested; the pantry adds them only when you click them, and `tests/test_typo_search.py` checks that foods the graph does not have (salmon, avocado, peanuts…) stay unknown.

**What connects two things?** Relate's `ALL SHORTEST` path selector returns every shortest walk, and a quantified path pattern filters each node *during* the search:

```cypher
MATCH (a) WHERE a.id = $a
MATCH (b) WHERE b.id = $b
MATCH p = ALL SHORTEST (a)(()-[:REQUIRES|REFERS_TO|INSTANCE_OF|IN_CONTEXT|HAS_SUBSTITUTION|REPLACEMENT|VALID_FOR|CONTAINS_ALLERGEN|DECLARES_ALLERGEN|MAY_CONTAIN]-
          (x WHERE (x.status IS NULL OR x.status IN ['approved', 'declared'])
                   AND (NOT x:Allergen OR x.id = $b) AND (NOT x:Product OR x.id = $b))){1,5}(b)
RETURN p
```

Three decisions, each measured on this graph:

- **Filter inside the pattern, not after.** `ALL SHORTEST ... WHERE all(n IN nodes(p) ...)` is fast but wrong: when the shortest walk crosses the pending banana-for-pancakes suggestion it is dropped and nothing comes back, although a valid 4-step chain exists. Inside the pattern the search only walks reviewed nodes, so it finds that chain.
- **Allergens and products only as ends.** Fourteen allergens shared by 98 products are hubs: through them, sesame "connects" to tomato rice in six meaningless steps, and the search took up to 27 s. As ends only, every pair tried answers in 2 to 250 ms.
- **No sources, prices, brands or stores, and at most 5 steps.** Those would link anything to anything; longer chains were only "both use salt" detours.

`GraphAdapter.connection` runs it with a 2 s `statement_timeout`, drops walks that differ only by a parallel relationship, and words each path ("uses 300 ml of", "contains the allergen"). `tests/test_connect.py` checks that approving the suggestion in a sandbox shortens the chain from 4 to 3 steps while the shared graph is unchanged.

**What if a source were wrong?** Provenance is only useful if you can follow it backwards. From one `Source`, walk to the approved swaps it backs, count who else backs each one, and find the recipes that offer it:

```cypher
MATCH (src:Source {id: $src})<-[:SUPPORTED_BY]-(s:Substitution {status: 'approved'})<-[:HAS_SUBSTITUTION]-(i:Ingredient)
OPTIONAL MATCH (s)-[:SUPPORTED_BY]->(o:Source) WHERE o <> src
WITH s, i, collect(DISTINCT o.publisher) AS still_backed_by
OPTIONAL MATCH (r:Recipe)-[:REQUIRES]->(ri:RecipeIngredient)-[:REFERS_TO]->(i)
WHERE EXISTS { MATCH (s)-[:VALID_FOR]->(c:CulinaryContext)
               WHERE EXISTS { (r)-[:IN_CONTEXT]->(c) } OR EXISTS { (ri)-[:IN_CONTEXT]->(c) } }
RETURN s.id, i.name, still_backed_by, size(still_backed_by) = 0 AS loses_its_only_source, collect(DISTINCT r.title) AS offered_in
```

For the NDSU sheet hosted by Purdue it answers in about 15 ms: 3 of its 5 swaps (milk → water + butter, sugar → brown sugar, sugar → honey) have no other source, and 7 recipes would stop offering one; the other 2 are also backed by UC ANR. Every egg swap survives losing any one of the three egg sources. It only reads: nothing is withdrawn. `tests/test_source_impact.py` checks that "offered in" matches, for all 18 approved swap–source links, exactly what each recipe page offers.

The web app shows the Cypher that ran for each answer under **How Relate answered this**; the MCP server's `graph_neighborhood` tool shows the typed relationships around any node.

## 4. What is done in Cypher and what is not (on purpose)

| In the graph (Cypher) | In Python |
|---|---|
| Which recipes match a pantry, what is missing | Unit conversion, scaling, nutrition sums, cost (used part vs whole packs) |
| Which swaps are valid in a dish, their sources and status | Choosing the cheapest product that fits the food rules |
| Products of an ingredient and their dated prices | Medians, price age, "old price" flags, coverage ("5 of 7 prices known") |
| Neighbourhood of a node, review history | Validation and rate limiting of writes |

Knowledge and its provenance live in the graph; arithmetic stays in deterministic, unit-tested code, so numbers are never produced by a model.

## 5. Isolation with files

Each demo visitor gets **their own copy of the seed file** (about 20 ms to copy). Writes, discoveries and suggestions go to that copy; *reset* deletes and re-copies it. A single-file embedded database makes per-user sandboxes trivial; for real accounts you would put users and a shared writable graph behind your own service (see [bring-your-own-data.md](bring-your-own-data.md)).

## 6. Explore it yourself

**In the app:** *How it connects → Ask the graph in Cypher* runs your own Cypher (`POST /v1/cypher`, examples at `GET /v1/cypher/examples`) and shows the rows, or the nodes and relationships as a graph. It cannot change the graph, in three layers:

1. write clauses (`CREATE`, `MERGE`, `SET`, `DELETE`, `REMOVE`, `DROP`, `LOAD`, `FOREACH`…) and multiple statements are refused before running (words inside strings do not count);
2. on your sandbox it runs inside a transaction that is **always rolled back**, and a result that reports any update is refused; without a session it runs on the shared copy opened `read_only=True`;
3. Relate's `statement_timeout` (2 s) cancels slow queries, and at most 200 rows come back.

The code is `run_console` in [`backend/graph/adapter.py`](../backend/graph/adapter.py); `tests/test_cypher_console.py` tries writes on both kinds of connection and checks the graph is unchanged.

**From the terminal:**

```bash
python scripts/cypher.py --examples          # 18 ready-made queries
python scripts/cypher.py --example 4         # which swaps are valid for pancakes
python scripts/cypher.py "MATCH (n) RETURN labels(n)[0] AS kind, count(*) AS n ORDER BY n DESC"
python scripts/cypher.py --param ing=ing_egg "MATCH (i:Ingredient {id: \$ing})-[:HAS_SUBSTITUTION]->(s) RETURN s.id, s.status"
```

The console works on a read-only copy, so it is safe to run while the API is up.

## Limits to know

- One writer process per file, so a high-traffic production setup needs your own service in front of the file. All Cypher lives in one module (`backend/graph/adapter.py`), which keeps a move to a networked Neo4j server local to that file; **that move was not tried here**, and Cypher differences between Relate and Neo4j were not checked. This repository demonstrates the embedded route.
- Nested values are stored as JSON strings (for example a nutrition profile's `values`); everything you filter or traverse is a real property or relationship.
