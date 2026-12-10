"""The only module that queries Relate. Every query is a fixed, parameterised template; labels/relationship types never come from users.

One adapter = one .rl file = one thread (Relate connections are thread-affine); the API runs all graph work on a dedicated thread.
"""
from __future__ import annotations

import json
import re
import time
import unicodedata
import uuid
from datetime import datetime, timezone

import relate


class NotFound(Exception):
    pass


def fold(s: str) -> str:
    return " ".join(re.split(r"[^a-z0-9]+", "".join(c for c in unicodedata.normalize("NFKD", s.lower()) if not unicodedata.combining(c)))).strip()


def fuzzy_terms(folded: str) -> str:
    """Lucene fuzzy terms for a folded query: edit distance 1 for words under 8 letters, 2 for longer ones; words under 4 letters are left out.
    Distance 2 on short words is too loose for food (salmon~2 matches almond)."""
    return " ".join(f"{w}~{1 if len(w) < 8 else 2}" for w in folded.split() if len(w) >= 4 and w.isalnum())


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# "What connects them?": the relationships a path may use (no sources, prices, brands or stores: those would link anything to anything).
CONNECT_RELS = "REQUIRES|REFERS_TO|INSTANCE_OF|IN_CONTEXT|HAS_SUBSTITUTION|REPLACEMENT|VALID_FOR|CONTAINS_ALLERGEN|DECLARES_ALLERGEN|MAY_CONTAIN"
CONNECT_MAX_HOPS = 5
CONNECT_QUERY = f"""MATCH (a) WHERE a.id = $a
MATCH (b) WHERE b.id = $b
MATCH p = ALL SHORTEST (a)(()-[:{CONNECT_RELS}]-(x WHERE (x.status IS NULL OR x.status IN ['approved', 'declared'])
                                                    AND (NOT x:Allergen OR x.id = $b) AND (NOT x:Product OR x.id = $b))){{1,{CONNECT_MAX_HOPS}}}(b)
RETURN p LIMIT $n"""


# How each relationship reads, forwards and backwards. A recipe line (RecipeIngredient) between REQUIRES and REFERS_TO is folded into "uses 30 g of".
VERBS = {
    "INSTANCE_OF": ("is a shop product for", "is sold as"), "IN_CONTEXT": ("is a kind of", "includes"),
    "HAS_SUBSTITUTION": ("can be replaced by", "replaces"), "REPLACEMENT": ("uses", "is used by"),
    "VALID_FOR": ("is documented for", "has the documented swap"), "CONTAINS_ALLERGEN": ("contains the allergen", "is in"),
    "DECLARES_ALLERGEN": ("declares", "is declared by"), "MAY_CONTAIN": ("may contain", "may be in"),
    "REQUIRES": ("needs the line", "is a line of"), "REFERS_TO": ("is", "is the ingredient of the line"),
}


def phrase_path(steps: list[dict], rels: list[dict]) -> dict:
    """The path as words: the things on it and the verb between each pair, with recipe lines folded into their quantity."""
    things, verbs, i = [steps[0]], [], 0
    while i < len(rels):
        mid = steps[i + 1]
        if mid["label"] == "RecipeIngredient" and i + 1 < len(rels):
            a, b = rels[i], rels[i + 1]
            if a["type"] == "REQUIRES" and b["type"] == "REFERS_TO" and a["forward"] and b["forward"]:
                verbs.append(f"uses {mid['name']} of"); things.append(steps[i + 2]); i += 2; continue
            if a["type"] == "REFERS_TO" and b["type"] == "REQUIRES" and not a["forward"] and not b["forward"]:
                verbs.append(f"is used ({mid['name']}) in"); things.append(steps[i + 2]); i += 2; continue
        fwd, back = VERBS.get(rels[i]["type"], (rels[i]["type"].lower(), rels[i]["type"].lower()))
        verbs.append(fwd if rels[i]["forward"] else back); things.append(mid); i += 1
    text = things[0]["name"] + "".join(f" {v} {t['name']}" for v, t in zip(verbs, things[1:]))
    return {"things": things, "verbs": verbs, "text": text}


# What if a source were wrong? Walk back from a Source to the approved swaps it backs, count who else backs each one,
# and find the recipes that offer it (the swap is documented for the recipe's dish kind or the line's own).
SOURCE_IMPACT_QUERY = """MATCH (src:Source {id: $src})<-[:SUPPORTED_BY]-(s:Substitution {status: 'approved'})<-[:HAS_SUBSTITUTION]-(i:Ingredient)
OPTIONAL MATCH (s)-[:SUPPORTED_BY]->(o:Source) WHERE o <> src
WITH s, i, collect(DISTINCT o.publisher) AS still_backed_by
OPTIONAL MATCH (s)-[rep:REPLACEMENT]->(j:Ingredient)
WITH s, i, still_backed_by, j ORDER BY rep.idx
WITH s, i, still_backed_by, collect(j.name) AS replacement
OPTIONAL MATCH (r:Recipe)-[:REQUIRES]->(ri:RecipeIngredient)-[:REFERS_TO]->(i)
WHERE EXISTS { MATCH (s)-[:VALID_FOR]->(c:CulinaryContext) WHERE EXISTS { (r)-[:IN_CONTEXT]->(c) } OR EXISTS { (ri)-[:IN_CONTEXT]->(c) } }
RETURN s.id AS swap, i.name AS replaces, replacement, still_backed_by, size(still_backed_by) = 0 AS loses_its_only_source,
       collect(DISTINCT r.title) AS offered_in
ORDER BY loses_its_only_source DESC, swap"""


class GraphAdapter:
    def __init__(self, database: str, read_only: bool = False):
        self._conn = relate.connect(database=database, read_only=read_only)
        self._log: list[dict] | None = None

    def close(self) -> None:
        self._conn.close()

    # ---- query log (shown in the UI as "How Relate answered this") -------------------------
    def begin_log(self) -> None:
        self._log = []

    def end_log(self) -> list[dict]:
        out: dict[tuple[str, str], dict] = {}
        for e in self._log or []:
            q = out.setdefault((e["purpose"], e["cypher"]), {**e, "count": 0, "rows": 0, "ms": 0.0})
            q["count"] += 1; q["rows"] += e["rows"]; q["ms"] += e["ms"]
        self._log = None
        return [{**q, "ms": round(q["ms"], 2)} for q in out.values()]

    def _rows(self, query: str, params: dict | None = None, purpose: str = "") -> list[dict]:
        t = time.perf_counter()
        rows = [dict(r) for r in self._conn.execute(query, params or {}).fetchall()]
        if self._log is not None:
            shown = {k: (v[:6] + ["…"] if isinstance(v, list) and len(v) > 6 else v) for k, v in (params or {}).items()}
            self._log.append({"purpose": purpose or "Read from the graph", "cypher": " ".join(query.split()), "params": json.loads(json.dumps(shown, default=str)),
                              "rows": len(rows), "ms": (time.perf_counter() - t) * 1000})
        return rows

    def _write(self, statements: list[tuple[str, dict]]) -> None:
        """All statements in one transaction; a failure rolls everything back."""
        self._conn.autocommit = False
        try:
            for q, p in statements:
                self._conn.execute(q, p)
            self._conn.commit()
        except Exception:
            self._conn.rollback()
            raise
        finally:
            self._conn.autocommit = True

    def recipes_with_allergens(self, recipe_ids: list[str], codes: list[str]) -> set[str]:
        """Recipes where a required (not optional) ingredient contains one of these allergens: a traversal, not a list lookup."""
        rows = self._rows("""
            MATCH (r:Recipe) WHERE r.id IN $ids AND EXISTS {
              MATCH (r)-[:REQUIRES]->(ri:RecipeIngredient)-[:REFERS_TO]->(:Ingredient)-[:CONTAINS_ALLERGEN]->(a:Allergen)
              WHERE a.code IN $codes AND coalesce(ri.optional, false) = false }
            RETURN r.id AS id""", {"ids": recipe_ids, "codes": codes}, purpose="Recipes that contain an allergen you avoid (Ingredient -CONTAINS_ALLERGEN-> Allergen)")
        return {r["id"] for r in rows}

    def connection(self, a_id: str, b_id: str, max_paths: int = 6, timeout_s: float = 2.0) -> dict:
        """What connects two things? Relate's ALL SHORTEST path selector over the knowledge relationships.

        Only reviewed nodes may sit in the middle of a path (a pending suggestion or a draft never connects anything),
        and allergens and products only as an end, so they cannot act as shortcuts between unrelated things."""
        ends = {r["key"]: r for r in self._rows(
            "MATCH (n) WHERE n.id IN [$a, $b] OR n.barcode IN [$a, $b] RETURN coalesce(n.barcode, n.id) AS key, n.id AS id, labels(n)[0] AS label, coalesce(n.title, n.name, n.id) AS name",
            {"a": a_id, "b": b_id}, "Find the two ends")}
        for k in (a_id, b_id):
            if k not in ends and not any(e["id"] == k for e in ends.values()):
                raise NotFound(k)
        a = ends.get(a_id) or next(e for e in ends.values() if e["id"] == a_id)
        b = ends.get(b_id) or next(e for e in ends.values() if e["id"] == b_id)
        if a["id"] == b["id"]:
            raise ValueError("pick two different things")
        prev = self._conn.statement_timeout
        self._conn.statement_timeout = timeout_s
        try:
            rows = self._rows(CONNECT_QUERY, {"a": a["id"], "b": b["id"], "n": max_paths * 4},
                              f"Shortest paths between the two (ALL SHORTEST, at most {CONNECT_MAX_HOPS} hops, reviewed nodes only)")
        except relate.Error as exc:
            if "timed out" in str(exc):
                raise ValueError(f"no answer within {timeout_s:g} s: try two things that are closer") from None
            raise
        finally:
            self._conn.statement_timeout = prev
        graph: dict = {"nodes": {}, "edges": {}}
        paths, seen = [], set()
        for r in rows:
            p = r["p"]
            sig = tuple(str(n.id) for n in p.nodes)
            if sig in seen:          # two relationships between the same pair (declares and may contain) give the same walk
                continue
            seen.add(sig)
            console_value(p, graph)
            props = [dict(n.items()) for n in p.nodes]
            steps = [{"key": str(n.id), "id": d.get("id") or d.get("barcode"), "label": list(n.labels)[0], "name": d.get("title") or d.get("name") or d.get("id")} for n, d in zip(p.nodes, props)]
            rels = [{"type": rel.type, "forward": str(rel.start_node) == steps[i]["key"]} for i, rel in enumerate(p.relationships)]
            paths.append({"steps": steps, "rels": rels, **phrase_path(steps, rels)})
            if len(paths) == max_paths:
                break
        return {"from": {k: a[k] for k in ("id", "label", "name")}, "to": {k: b[k] for k in ("id", "label", "name")},
                "hops": len(paths[0]["rels"]) if paths else None, "paths": paths, "max_hops": CONNECT_MAX_HOPS,
                "graph": {"nodes": list(graph["nodes"].values()), "edges": list(graph["edges"].values())}}

    def ping(self) -> bool:
        return bool(self._rows("RETURN 1 AS ok"))

    # ---- impact: what if a source were wrong? ------------------------------------------
    def swap_sources(self) -> list[dict]:
        return self._rows("""MATCH (src:Source)<-[:SUPPORTED_BY]-(s:Substitution {status: 'approved'})
                             RETURN src.id AS id, src.title AS title, src.publisher AS publisher, count(s) AS swaps ORDER BY publisher, title""",
                          purpose="Sources that back approved swaps")

    def source_impact(self, source_id: str) -> dict:
        """Read-only what-if: if this source were withdrawn, which approved swaps lose their only source and which recipes stop offering them.
        A swap backed by another source too stays. 'Offered in' uses the app's own rule: the swap is documented for the recipe's or the line's dish kind."""
        src = self._rows("MATCH (s:Source {id: $id}) RETURN properties(s) AS p", {"id": source_id}, "Find the source")
        if not src:
            raise NotFound(source_id)
        rows = self._rows(SOURCE_IMPACT_QUERY, {"src": source_id}, "Swaps this source backs, who else backs them, and the recipes that offer them")
        swaps = [{"id": r["swap"], "replaces": r["replaces"], "with": r["replacement"], "still_backed_by": r["still_backed_by"],
                  "loses_its_only_source": r["loses_its_only_source"], "offered_in": sorted(r["offered_in"])} for r in rows]
        lost = [s for s in swaps if s["loses_its_only_source"]]
        p = src[0]["p"]
        return {"source": {k: p.get(k) for k in ("id", "title", "publisher", "url", "kind", "retrieved")},
                "swaps": swaps,
                "summary": {"swaps": len(swaps), "would_lose_only_source": len(lost), "still_backed": len(swaps) - len(lost),
                            "recipes_that_would_stop_offering_a_swap": sorted({t for s in lost for t in s["offered_in"]})},
                "note": "Nothing is changed: this only reads the graph. Pending suggestions are not counted."}

    def stats(self) -> dict:
        nodes = {r["l"]: r["n"] for r in self._rows("MATCH (n) RETURN labels(n)[0] AS l, count(*) AS n ORDER BY l")}
        rels = self._rows("MATCH ()-[r]->() RETURN count(r) AS n")[0]["n"]
        return {"nodes": nodes, "relationships": rels, "freshness": self.freshness()}

    def freshness(self) -> dict:
        """How fresh the data is, read from the graph: when each public dataset was fetched, and how recent the prices are."""
        datasets = self._rows("MATCH (s:Source {kind: 'dataset'}) RETURN s.name AS name, s.retrieved AS retrieved ORDER BY name", purpose="When each public dataset was fetched")
        fetched = max((d["retrieved"] for d in datasets if d["retrieved"]), default=None)
        since = None
        if fetched:
            y, m, d = (int(x) for x in fetched.split("-"))
            since = f"{y - 1:04d}-{m:02d}-{28 if (m, d) == (2, 29) else d:02d}"      # one year earlier (29 Feb has no twin)
        p = self._rows("""MATCH (o:PriceObservation)
                          RETURN count(o) AS total, min(o.observed_at) AS oldest, max(o.observed_at) AS newest,
                                 count(CASE WHEN o.observed_at >= $since THEN 1 END) AS recent""",
                       {"since": since or "9999"}, "How recent the prices are")[0]
        return {"fetched": fetched, "datasets": datasets,
                "prices": {"total": p["total"], "oldest": p["oldest"], "newest": p["newest"], "since": since, "in_the_year_before_fetch": p["recent"]}}

    # ---- ingredients --------------------------------------------------------------------
    def ingredients(self) -> list[dict]:
        return [dict(r["p"]) for r in self._rows("MATCH (i:Ingredient) RETURN properties(i) AS p ORDER BY i.name", purpose="List canonical ingredients")]

    def resolve(self, text: str, limit: int = 6) -> list[dict]:
        """Exact name/alias first, then the full-text index. Never merges ambiguous matches: returns candidates with how they matched."""
        q = fold(text)
        if not q:
            return []
        out: dict[str, dict] = {}
        for i in self._rows("MATCH (i:Ingredient) WHERE i.status = 'approved' OR i.status = 'pending_review' RETURN properties(i) AS p", purpose="Match the typed text against names and aliases"):
            p = i["p"]
            names = [fold(p["name"])] + [fold(a) for a in (p.get("aliases") or [])]
            if q in names:
                out[p["id"]] = {"id": p["id"], "name": p["name"], "match": "exact", "score": 1.0, "status": p.get("status")}
        if len(out) < limit:
            terms = " ".join(w for w in q.split() if len(w) > 1)
            if terms:
                for r in self._rows("CALL db.index.fulltext.queryNodes('ingredient_search', $q) YIELD node, score RETURN properties(node) AS p, score ORDER BY score DESC LIMIT $n",
                                    {"q": terms, "n": limit}, "Full-text search of ingredient names and aliases"):
                    p = r["p"]
                    if p["id"] not in out:
                        out[p["id"]] = {"id": p["id"], "name": p["name"], "match": "text", "score": round(float(r["score"]), 3), "status": p.get("status")}
        if not out:      # nothing at all: maybe a typo ("bananna", "yogourt"). Only suggested, never picked for the user.
            fuzzy = fuzzy_terms(q)
            if fuzzy:
                for r in self._rows("CALL db.index.fulltext.queryNodes('ingredient_search', $q) YIELD node, score RETURN properties(node) AS p, score ORDER BY score DESC LIMIT $n",
                                    {"q": fuzzy, "n": limit}, "Nothing matched: full-text search again, tolerating one typo per word (two in long words)"):
                    p = r["p"]
                    if p.get("status") in ("approved", "pending_review"):
                        out[p["id"]] = {"id": p["id"], "name": p["name"], "match": "spelling", "score": round(float(r["score"]), 3), "status": p.get("status")}
        order = {"exact": 0, "text": 1, "spelling": 2}
        return sorted(out.values(), key=lambda x: (order[x["match"]], -x["score"]))[:limit]

    def ingredient_facts(self, ids: list[str]) -> dict[str, dict]:
        """Per ingredient: conversion data, CIQUAL profile and priced products (with their observations)."""
        facts: dict[str, dict] = {}
        for r in self._rows("MATCH (i:Ingredient) WHERE i.id IN $ids OPTIONAL MATCH (i)-[:HAS_PROFILE]->(p:NutritionProfile) RETURN properties(i) AS i, properties(p) AS p",
                            {"ids": ids}, "Ingredient conversion data and nutrition profile"):
            i, p = r["i"], r["p"] or {}
            facts[i["id"]] = {"ingredient": i, "profile": {"values": json.loads(p.get("values") or "{}"), "texts": json.loads(p.get("texts") or "{}"), "source": "src_ciqual", "name": p.get("name")} if p else None, "products": []}
        prods: dict[str, dict] = {}
        for r in self._rows("MATCH (p:Product)-[:INSTANCE_OF]->(i:Ingredient) WHERE i.id IN $ids RETURN i.id AS iid, properties(p) AS p ORDER BY p.name", {"ids": ids}, "Products that are instances of these ingredients"):
            p = dict(r["p"]); p["observations"] = []
            prods[p["barcode"]] = p
            facts[r["iid"]]["products"].append(p)
        if prods:
            for r in self._rows("MATCH (p:Product)-[:HAS_PRICE]->(o:PriceObservation)-[:OBSERVED_AT]->(s:Store) WHERE p.barcode IN $codes RETURN p.barcode AS b, o.amount AS amount, o.observed_at AS date, o.discounted AS disc, s.name AS store, s.city AS city ORDER BY o.observed_at DESC",
                                {"codes": list(prods)}, "Price observations with their store and date"):
                prods[r["b"]]["observations"].append({"amount": r["amount"], "date": r["date"], "discounted": r["disc"], "store": r["store"], "city": r["city"]})
        return facts

    # ---- recipes ------------------------------------------------------------------------
    def search_recipes(self, pantry_ids: list[str], limit: int = 20) -> list[dict]:
        rows = self._rows(
            """MATCH (r:Recipe)-[:REQUIRES]->(ri:RecipeIngredient)-[:REFERS_TO]->(i:Ingredient)
               WHERE coalesce(ri.optional, false) = false
               WITH r, collect(DISTINCT i.id) AS required
               WITH r, required, [x IN required WHERE x IN $pantry_ids] AS matched
               WHERE size(matched) > 0
               RETURN r.id AS id, r.title AS title, r.servings AS servings, r.minutes AS minutes, r.cuisine AS cuisine, required, matched,
                      toFloat(size(matched)) / size(required) AS coverage, [x IN required WHERE NOT x IN $pantry_ids] AS missing
               ORDER BY coverage DESC, size(missing) ASC, title ASC LIMIT $n""", {"pantry_ids": pantry_ids, "n": limit}, "Rank recipes by how many required ingredients are in the pantry")
        return rows

    def recipe(self, recipe_id: str) -> dict:
        r = self._rows("MATCH (r:Recipe {id: $id}) OPTIONAL MATCH (r)-[:IN_CONTEXT]->(c:CulinaryContext) RETURN properties(r) AS r, collect(c.id) AS ctx", {"id": recipe_id}, "Load the recipe and its culinary contexts")
        if not r:
            raise NotFound(recipe_id)
        lines = self._rows("""MATCH (r:Recipe {id: $id})-[:REQUIRES]->(ri:RecipeIngredient)-[:REFERS_TO]->(i:Ingredient)
                              OPTIONAL MATCH (ri)-[:IN_CONTEXT]->(c:CulinaryContext)
                              RETURN ri.id AS id, ri.amount AS amount, ri.unit AS unit, ri.optional AS optional, ri.preparation AS preparation, i.id AS ing, i.name AS ing_name, collect(c.id) AS ctx
                              ORDER BY ri.id""", {"id": recipe_id}, "Load the recipe lines and the ingredients they refer to")
        rec = dict(r[0]["r"]); rec["contexts"] = r[0]["ctx"]
        rec["lines"] = sorted(lines, key=lambda x: int(x["id"].rsplit("_", 1)[1]))
        return rec

    def context_names(self) -> dict[str, str]:
        return {r["id"]: r["name"] for r in self._rows("MATCH (c:CulinaryContext) RETURN c.id AS id, c.name AS name", purpose="Culinary context names")}

    def recipe_list(self) -> list[dict]:
        return [dict(x["p"]) for x in self._rows("MATCH (r:Recipe) RETURN properties(r) AS p ORDER BY r.title", purpose="List recipes")]

    def create_recipe_draft(self, rid: str, d: dict) -> None:
        stm = [("MERGE (r:Recipe {id:$id}) SET r.name=$t, r.title=$t, r.servings=$s, r.cuisine='user draft', r.minutes=$m, r.instructions=$ins, r.license='user-submitted (not reviewed)', r.status='draft', r.created_at=$at",
                {"id": rid, "t": d["title"], "s": d["servings"], "m": d.get("minutes"), "ins": d.get("instructions", []), "at": now_iso()})]
        for cx in d.get("context_ids", []):
            stm.append(("MATCH (r:Recipe {id:$r}), (c:CulinaryContext {id:$c}) MERGE (r)-[:IN_CONTEXT]->(c)", {"r": rid, "c": cx}))
        for k, ln in enumerate(d["lines"]):
            ri = f"{rid}_{k}"
            stm.append(("MERGE (n:RecipeIngredient {id:$id}) SET n.name=$nm, n.amount=$a, n.unit=$u, n.optional=false", {"id": ri, "nm": f"{ln['amount']} {ln['unit']}", "a": ln["amount"], "u": ln["unit"]}))
            stm.append(("MATCH (r:Recipe {id:$r}), (ri:RecipeIngredient {id:$ri}), (i:Ingredient {id:$i}) MERGE (r)-[:REQUIRES]->(ri) MERGE (ri)-[:REFERS_TO]->(i)", {"r": rid, "ri": ri, "i": ln["ingredient_id"]}))
        self._write(stm)

    # ---- substitutions ------------------------------------------------------------------
    def substitutions_for(self, ingredient_ids: list[str], statuses: tuple[str, ...] = ("approved",)) -> list[dict]:
        rows = self._rows(
            """MATCH (i:Ingredient)-[:HAS_SUBSTITUTION]->(s:Substitution)
               WHERE i.id IN $ids AND s.status IN $statuses
               OPTIONAL MATCH (s)-[rep:REPLACEMENT]->(j:Ingredient)
               WITH i, s, rep, j ORDER BY rep.idx
               WITH i, s, collect({ing: j.id, name: j.name, ml_per_unit: rep.ml_per_unit, volume_ratio: rep.volume_ratio, note: rep.note}) AS replacements
               OPTIONAL MATCH (s)-[:VALID_FOR]->(c:CulinaryContext)
               WITH i, s, replacements, collect(DISTINCT c.id) AS contexts
               OPTIONAL MATCH (s)-[:SUPPORTED_BY]->(e:Source)
               RETURN i.id AS ingredient, properties(s) AS s, replacements, contexts, collect(DISTINCT {id: e.id, title: e.title, publisher: e.publisher, url: e.url}) AS sources""",
            {"ids": ingredient_ids, "statuses": list(statuses)}, "Substitutions with their replacements, valid contexts and sources")
        out = []
        for r in rows:
            s = dict(r["s"]); s["ingredient"] = r["ingredient"]; s["replacements"] = r["replacements"]; s["contexts"] = r["contexts"]
            s["sources"] = [x for x in r["sources"] if x["id"]]
            out.append(s)
        return out

    def sources(self, ids: list[str]) -> list[dict]:
        return [dict(r["p"]) for r in self._rows("MATCH (s:Source) WHERE s.id IN $ids RETURN properties(s) AS p", {"ids": ids}, "Load sources")]

    # ---- graph exploration ------------------------------------------------------------
    def neighborhood(self, node_id: str, limit: int = 60) -> dict:
        center = self._rows("MATCH (n) WHERE n.id = $id RETURN properties(n) AS p, labels(n) AS l", {"id": node_id}, "Find the node")
        if not center:
            raise NotFound(node_id)
        rows = self._rows(
            """MATCH (n {id: $id})-[r]-(m)
               RETURN type(r) AS t, startNode(r).id AS src, endNode(r).id AS dst, properties(r) AS rp, properties(m) AS mp, labels(m) AS ml, id(m) AS mid
               ORDER BY t, m.name LIMIT $n""", {"id": node_id, "n": limit + 1}, "Expand the node: bounded one-hop neighbourhood")
        truncated = len(rows) > limit
        nodes = {node_id: {**dict(center[0]["p"]), "_labels": center[0]["l"]}}
        edges = []
        for r in rows[:limit]:
            mp = dict(r["mp"]); mid = mp.get("id") or mp.get("barcode")
            nodes.setdefault(mid, {**mp, "_labels": r["ml"]})
            edges.append({"type": r["t"], "source": r["src"], "target": r["dst"], "props": r["rp"]})
        if "Recipe" in center[0]["l"]:       # a recipe's lines are plumbing: also show the ingredients they refer to
            for r in self._rows("MATCH (n:Recipe {id: $id})-[:REQUIRES]->(ri)-[:REFERS_TO]->(i:Ingredient) RETURN ri.id AS ri, properties(i) AS ip, labels(i) AS il LIMIT $n", {"id": node_id, "n": limit}, "Also load the ingredients the recipe lines refer to"):
                ip = dict(r["ip"])
                nodes.setdefault(ip["id"], {**ip, "_labels": r["il"]})
                edges.append({"type": "REFERS_TO", "source": r["ri"], "target": ip["id"], "props": {}})
        for n in nodes.values():
            for big in ("instructions", "values", "texts"):
                n.pop(big, None)
        return {"nodes": list(nodes.values()), "edges": edges, "truncated": truncated}

    # ---- contributions and review -----------------------------------------------------
    def contributions(self, statuses: list[str] | None = None) -> list[dict]:
        rows = self._rows(
            """MATCH (q:Contribution)-[:PROPOSES]->(s:Substitution)
               OPTIONAL MATCH (rv:Review)-[:REVIEWS]->(q)
               WITH q, s, rv ORDER BY rv.created_at
               WITH q, s, collect(properties(rv)) AS reviews
               RETURN properties(q) AS q, s.id AS sub_id ORDER BY q.created_at DESC, q.id""", purpose="Review queue: contributions and their reviews")
        out = []
        for r in rows:
            if statuses and r["q"]["status"] not in statuses:
                continue
            out.append({**dict(r["q"]), "substitution_id": r["sub_id"]})
        return out

    def create_contribution(self, c: dict) -> None:
        sid, cid = c["substitution_id"], c["id"]
        stm: list[tuple[str, dict]] = [
            ("MERGE (s:Substitution {id:$id}) SET s.name=$name, s.status='pending', s.function=$fn, s.limitations=$lim, s.revision=1", {"id": sid, "name": c["name"], "fn": c["function"], "lim": c.get("limitations", "")}),
            ("MATCH (i:Ingredient {id:$i}), (s:Substitution {id:$s}) MERGE (i)-[:HAS_SUBSTITUTION]->(s)", {"i": c["ingredient"], "s": sid}),
        ]
        for k, rep in enumerate(c["replacements"]):
            stm.append(("MATCH (s:Substitution {id:$s}), (j:Ingredient {id:$j}) MERGE (s)-[r:REPLACEMENT {idx:$k}]->(j) SET r.ml_per_unit=$mpu, r.volume_ratio=$vr, r.note=$note",
                        {"s": sid, "j": rep["ing"], "k": k, "mpu": rep.get("ml_per_unit"), "vr": rep.get("volume_ratio"), "note": rep.get("note", "")}))
        for cx in c["contexts"]:
            stm.append(("MATCH (s:Substitution {id:$s}), (x:CulinaryContext {id:$c}) MERGE (s)-[:VALID_FOR]->(x)", {"s": sid, "c": cx}))
        for ns in c.get("new_sources", []):
            stm.insert(0, ("MERGE (e:Source {id:$id}) SET e.name=$title, e.title=$title, e.url=$url, e.publisher='submitted by a user (not verified)', e.license='unknown', e.kind='user-submitted', e.retrieved=$at, e.note='Link only: the page was not fetched or checked.'", ns | {"at": now_iso()}))
        for src in c["source_ids"]:
            stm.append(("MATCH (s:Substitution {id:$s}), (e:Source {id:$e}) MERGE (s)-[:SUPPORTED_BY]->(e)", {"s": sid, "e": src}))
        stm.append(("MERGE (q:Contribution {id:$id}) SET q.name=$name, q.status='pending', q.revision=1, q.label=$label, q.note=$note, q.author=$author, q.created_at=$at",
                    {"id": cid, "name": "Proposal: " + sid, "label": c.get("label", "User proposal"), "note": c.get("note", ""), "author": c["author"], "at": now_iso()}))
        stm.append(("MATCH (q:Contribution {id:$q}), (s:Substitution {id:$s}) MERGE (q)-[:PROPOSES]->(s)", {"q": cid, "s": sid}))
        self._write(stm)

    def contribution(self, cid: str) -> dict:
        rows = self._rows("MATCH (q:Contribution {id:$id})-[:PROPOSES]->(s:Substitution) RETURN properties(q) AS q, s.id AS sid, s.status AS sstatus", {"id": cid}, "Load the contribution")
        if not rows:
            raise NotFound(cid)
        return {**dict(rows[0]["q"]), "substitution_id": rows[0]["sid"], "substitution_status": rows[0]["sstatus"]}

    def review(self, cid: str, decision: str, rationale: str, reviewer: str) -> dict:
        """Approve, reject or request changes in ONE transaction. The review node and the new status are written together."""
        c = self.contribution(cid)
        status = {"approve": "approved", "reject": "rejected", "changes": "changes_requested"}[decision]
        rid = "review_" + uuid.uuid4().hex[:10]
        sub_status = {"approved": "approved", "rejected": "rejected", "changes_requested": "pending"}[status]
        self._write([
            ("MATCH (q:Contribution {id:$q}) SET q.status=$st, q.revision=q.revision+1", {"q": cid, "st": status}),
            ("MATCH (s:Substitution {id:$s}) SET s.status=$st, s.revision=coalesce(s.revision,1)+1", {"s": c["substitution_id"], "st": sub_status}),
            ("MERGE (r:Review {id:$id}) SET r.name=$name, r.decision=$d, r.rationale=$why, r.reviewer=$who, r.created_at=$at", {"id": rid, "name": f"Review: {decision}", "d": decision, "why": rationale, "who": reviewer, "at": now_iso()}),
            ("MATCH (r:Review {id:$id}), (q:Contribution {id:$q}) MERGE (r)-[:REVIEWS]->(q)", {"id": rid, "q": cid}),
        ])
        return {"review_id": rid, "status": status}

    def reviews(self, cid: str) -> list[dict]:
        return [dict(r["p"]) for r in self._rows("MATCH (r:Review)-[:REVIEWS]->(q:Contribution {id:$id}) RETURN properties(r) AS p ORDER BY r.created_at", {"id": cid}, "Reviews of this contribution")]

    def reset_check(self) -> int:
        return self._rows("MATCH (n) RETURN count(n) AS n")[0]["n"]


# ---- the read-only Cypher console ------------------------------------------------------------
WRITE_WORDS = re.compile(r"\b(CREATE|MERGE|DELETE|DETACH|SET|REMOVE|DROP|LOAD|FOREACH|ALTER|GRANT|DENY|REVOKE)\b", re.IGNORECASE)


def strip_literals(query: str) -> str:
    """The query without string literals, backtick names and comments, so a word inside 'a text' is not mistaken for a clause."""
    return re.sub(r"'(?:\\.|[^'\\])*'|\"(?:\\.|[^\"\\])*\"|`[^`]*`|//[^\n]*|/\*.*?\*/", " ", query, flags=re.S)


def console_value(v, graph: dict):
    """JSON-safe value for the console table; nodes and relationships are also collected for the result graph."""
    if isinstance(v, relate.Node):
        props = dict(v.items())
        graph["nodes"].setdefault(str(v.id), {"key": str(v.id), "labels": list(v.labels), "props": props})
        return {"_node": str(v.id), "labels": list(v.labels), "props": props}
    if isinstance(v, relate.Relationship):
        graph["edges"].setdefault(str(v.id), {"key": str(v.id), "type": v.type, "source": str(v.start_node), "target": str(v.end_node), "props": dict(v.items())})
        return {"_rel": str(v.id), "type": v.type, "props": dict(v.items())}
    if isinstance(v, relate.Path):
        return {"_path": [console_value(n, graph) for n in v.nodes], "rels": [console_value(r, graph) for r in v.relationships]}
    if isinstance(v, dict):
        return {k: console_value(x, graph) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [console_value(x, graph) for x in v]
    if v is None or isinstance(v, (bool, int, float, str)):
        return v
    return v.isoformat() if hasattr(v, "isoformat") else str(v)


def run_console(adapter: "GraphAdapter", query: str, params: dict, max_rows: int, timeout_s: float, rollback: bool) -> dict:
    """Run one user-written Cypher statement without any chance of changing the graph.

    Three layers: write clauses are refused before running; on a writable sandbox the statement runs inside a transaction that is
    always rolled back; on the shared seed the connection itself is read-only. Relate's statement_timeout cancels slow queries."""
    q = query.strip().rstrip(";").strip()
    if not q:
        raise ValueError("write a Cypher query")
    bare = strip_literals(q)
    if ";" in bare:
        raise ValueError("one statement at a time")
    hit = WRITE_WORDS.search(bare)
    if hit:
        raise ValueError(f"the console is read-only: {hit.group(1).upper()} is not allowed here (suggestions go through the review flow)")
    conn = adapter._conn
    prev = conn.statement_timeout
    conn.statement_timeout = timeout_s
    if rollback:
        conn.autocommit = False
    t = time.perf_counter()
    try:
        cur = conn.execute(q, params)
        columns = list(cur.columns or [])
        raw = cur.fetchmany(max_rows + 1)
        stats = cur.stats or {}
    except relate.Error as exc:
        msg = str(exc).strip()
        if "timed out" in msg:
            raise ValueError(f"stopped after {timeout_s:g} s: add a LIMIT or a more selective MATCH") from None
        raise ValueError(msg.splitlines()[0][:300] if msg else type(exc).__name__) from None
    finally:
        if rollback:
            conn.rollback()
            conn.autocommit = True
        conn.statement_timeout = prev
    ms = (time.perf_counter() - t) * 1000
    if any(v for v in stats.values() if isinstance(v, (int, float))):
        raise ValueError("the console is read-only: that statement tried to change the graph and was rolled back")
    graph: dict = {"nodes": {}, "edges": {}}
    rows = [{c: console_value(r[c], graph) for c in columns} for r in raw[:max_rows]]
    edges = [e for e in graph["edges"].values() if e["source"] in graph["nodes"] and e["target"] in graph["nodes"]]
    return {"columns": columns, "rows": rows, "truncated": len(raw) > max_rows, "ms": round(ms, 2),
            "graph": {"nodes": list(graph["nodes"].values()), "edges": edges}}
