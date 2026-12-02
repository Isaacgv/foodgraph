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


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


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

    def ping(self) -> bool:
        return bool(self._rows("RETURN 1 AS ok"))

    def stats(self) -> dict:
        nodes = {r["l"]: r["n"] for r in self._rows("MATCH (n) RETURN labels(n)[0] AS l, count(*) AS n ORDER BY l")}
        rels = self._rows("MATCH ()-[r]->() RETURN count(r) AS n")[0]["n"]
        return {"nodes": nodes, "relationships": rels}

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
        return sorted(out.values(), key=lambda x: (x["match"] != "exact", -x["score"]))[:limit]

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
