"""FoodGraph HTTP API (v1). Deterministic calculations; the graph (Relate) holds the knowledge; no LLM is required.

Reads without a session use the shared read-only seed. Writes need a demo workspace (POST /v1/demo/session): an isolated copy of the
graph with contributor and reviewer roles. See docs/architecture.md.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import os
import re
import shutil
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from urllib.parse import urlparse

from fastapi import FastAPI, Header, HTTPException, Query, Request

from backend import providers, schemas
from backend.calculations import engine as calc
from backend.graph.adapter import GraphAdapter, NotFound, fold, run_console
from backend.graph.examples import EXAMPLES as CYPHER_EXAMPLES
from backend.graph.seed import ALLERGEN_ALIAS, ALLERGENS
from backend.sessions import AuthError, Workspaces

ROOT = Path(__file__).resolve().parent.parent
CALC_VERSION = "foodgraph-calc/0.1"
CONSOLE_MAX_ROWS, CONSOLE_TIMEOUT_S = 200, 2.0                  # the in-app Cypher console: bounded rows and time
WEB_DIR = Path(__file__).resolve().parent / "web"           # the built frontend (npm run build:web), committed so users need no Node
STAPLES = ["ing_salt", "ing_water"]
DIET_ORDER = ["vegan", "vegetarian"]
ALLERGEN_RULES = {"gluten", "milk", "egg", "nuts", "soybeans", "peanuts", "fish", "sesame-seeds"}
RULES = ALLERGEN_RULES | {"lactose", "colourings"}


def additive_class(code: str) -> str:
    """Functional class of an E-number by its range (EU numbering): approximate, labelled as such."""
    try:
        n = int("".join(c for c in code if c.isdigit())[:4])
    except ValueError:
        return "additive"
    for lo, hi, name in [(100, 199, "colour"), (200, 299, "preservative"), (300, 399, "antioxidant / acidity regulator"), (400, 499, "thickener / emulsifier / stabiliser"),
                         (500, 599, "acidity regulator / anti-caking"), (600, 699, "flavour enhancer"), (900, 999, "glazing / sweetener"), (1000, 1599, "other")]:
        if lo <= n <= hi:
            return name
    return "additive"


def is_colour(code: str) -> bool:
    return additive_class(code) == "colour"


def product_fits(p: dict, avoid: list[str], ingredient: dict | None = None) -> bool:
    """Unknown is not safe: with a rule on, a product without label data is NOT offered."""
    rules = [r for r in avoid if r in RULES]
    if not rules:
        return True
    declared = bool(p.get("allergens_declared"))
    # the generic ingredient counts too: a butter whose label forgot to list milk is still butter
    risk = set(p.get("allergens") or []) | set(p.get("traces") or []) | set((ingredient or {}).get("allergens") or [])
    for r in rules:
        if r in ALLERGEN_RULES:
            if not declared or r in risk:
                return False
        elif r == "lactose":
            if not declared or ("milk" in risk and not p.get("lactose_free_label")):
                return False
        elif r == "colourings":
            if not (p.get("colourings_free_label") or declared) or any(is_colour(a) for a in p.get("additives") or []):
                return False
    return True


@dataclass
class Ctx:
    adapter: GraphAdapter
    workspace: str | None
    user: str | None
    role: str | None

    @property
    def writable(self) -> bool:
        return self.workspace is not None


def create_app(seed_file: str | None = None, run_dir: str | None = None, fetch=None) -> FastAPI:
    seed_file = Path(seed_file or os.environ.get("FOODGRAPH_SEED", ROOT / "data" / "store" / "foodgraph.rl"))
    run_dir = Path(run_dir or os.environ.get("FOODGRAPH_RUN_DIR", ROOT / ".runtime"))
    fetch = fetch or providers.http_json
    pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="relate")      # Relate connections are thread-affine
    state: dict = {"base": None, "ws": None, "jobs": {}, "rate": {}, "confirmed": {}}

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        def start():
            run_dir.mkdir(parents=True, exist_ok=True)
            base = run_dir / "base.rl"
            for f in run_dir.glob("base.rl*"):
                f.unlink(missing_ok=True)
            shutil.copy(seed_file, base)
            state["base"] = GraphAdapter(str(base), read_only=True)
            state["ws"] = Workspaces(seed_file, run_dir, lambda path: GraphAdapter(path))
        await asyncio.get_running_loop().run_in_executor(pool, start)
        yield
        def stop():
            state["ws"].close_all(); state["base"].close()
        await asyncio.get_running_loop().run_in_executor(pool, stop)
        pool.shutdown()

    app = FastAPI(title="FoodGraph API", version="0.1.0", lifespan=lifespan,
                  description="Recipes, ingredients, products, nutrition, prices and documented substitutions as a graph. Estimates, not medical or allergy advice.")

    # ---- plumbing -----------------------------------------------------------------------
    def resolve_ctx(token: str | None) -> Ctx:
        if not token:
            return Ctx(state["base"], None, None, None)
        try:
            ws, user, role = state["ws"].verify(token)
        except AuthError as exc:
            raise HTTPException(401, str(exc))
        return Ctx(state["ws"].adapters[ws], ws, user, role)

    async def on_graph(fn, token: str | None = None, log: bool = False):
        def run():
            ctx = resolve_ctx(token)
            if log:
                ctx.adapter.begin_log()
            try:
                out = fn(ctx)
            except NotFound as exc:
                raise HTTPException(404, f"not found: {exc}")
            except ValueError as exc:
                raise HTTPException(422, str(exc))
            finally:
                q = ctx.adapter.end_log() if log else None
            if log and isinstance(out, dict):
                out["queries"] = q
            return out
        return await asyncio.get_running_loop().run_in_executor(pool, run)

    def need_write(ctx: Ctx, role: str | None = None) -> None:
        if not ctx.writable:
            raise HTTPException(401, "start a demo session first (POST /v1/demo/session): the shared seed is read-only")
        if role and ctx.role != role:
            raise HTTPException(403, f"this action needs the {role} role")

    def rate(key: str, limit: int, window: int = 60) -> None:
        now = time.time()
        hits = [t for t in state["rate"].get(key, []) if now - t < window]
        if len(hits) >= limit:
            raise HTTPException(429, "too many requests; wait a moment")
        state["rate"][key] = hits + [now]

    # ---- domain helpers (graph thread) ------------------------------------------------------
    def recipe_facts(a: GraphAdapter, rec: dict, extra_ids: list[str] = ()) -> dict[str, dict]:
        return a.ingredient_facts(sorted({ln["ing"] for ln in rec["lines"]} | set(extra_ids)))

    def diet_and_allergens(rec_lines: list[calc.Line], facts: dict) -> dict:
        diets = [d for d in DIET_ORDER if all(d in facts[l.ing_id]["ingredient"].get("dietary", []) for l in rec_lines if not l.optional)]
        allergens = sorted({x for l in rec_lines if not l.optional for x in facts[l.ing_id]["ingredient"].get("allergens", [])})
        return {"dietary_labels": diets[:1] if "vegan" in diets else diets, "contains_allergens": allergens,
                "note": "From the ingredients' generic profiles. Packaged products can differ: read the label. Unknown is not safe."}

    def base_lines(rec: dict, servings: float) -> list[calc.Line]:
        return [calc.Line(ln["ing"], ln["ing_name"], calc.scale(ln["amount"], rec["servings"], servings), ln["unit"], bool(ln["optional"]), ln["preparation"] or "") for ln in rec["lines"]]

    def valid_subs(a: GraphAdapter, rec: dict, statuses=("approved",)) -> dict[str, list[dict]]:
        """Substitutions per recipe line, split into documented-for-this-context and documented-only-elsewhere."""
        subs = a.substitutions_for(sorted({ln["ing"] for ln in rec["lines"]}), statuses)
        out: dict[str, list[dict]] = {}
        for ln in rec["lines"]:
            ctxs = set(rec["contexts"]) | set(ln["ctx"])
            items = []
            for s in subs:
                if s["ingredient"] != ln["ing"]:
                    continue
                items.append({**s, "valid_here": bool(ctxs & set(s["contexts"])), "matching_contexts": sorted(ctxs & set(s["contexts"]))})
            out[ln["id"]] = items
        return out

    def explain_sub(s: dict, names: dict[str, str], ctx_names: dict[str, str]) -> dict:
        return {"id": s["id"], "status": s["status"], "function": s.get("function"), "limitations": s.get("limitations"), "valid_here": s["valid_here"],
                "valid_for": [ctx_names.get(c, c) for c in s["contexts"]],
                "replacements": [{"ingredient_id": r["ing"], "name": r["name"], "note": r["note"], "ml_per_unit": r["ml_per_unit"], "volume_ratio": r["volume_ratio"]} for r in s["replacements"]],
                "sources": s["sources"]}

    def compute(ctx: Ctx, recipe_id: str, req: schemas.CalcRequest) -> dict:
        a = ctx.adapter
        rec = a.recipe(recipe_id)
        today = date.today()
        statuses = ("approved", "pending") if req.include_pending else ("approved",)
        subs_by_line = valid_subs(a, rec, statuses)
        chosen_subs = {}
        for line_id, sid in req.substitutions.items():
            line = next((l for l in rec["lines"] if l["id"] == line_id), None)
            if not line:
                raise ValueError(f"unknown recipe line {line_id}")
            s = next((x for x in subs_by_line[line_id] if x["id"] == sid), None)
            if s is None:
                raise ValueError(f"substitution {sid} is not available for {line['ing_name']} (unknown, rejected or not approved)")
            if not s["valid_here"]:
                raise ValueError(f"substitution {sid} is documented for other contexts, not for this dish")
            chosen_subs[line_id] = s
        extra = [r["ing"] for s in chosen_subs.values() for r in s["replacements"]]
        facts = recipe_facts(a, rec, extra)
        orig_lines = base_lines(rec, req.servings)
        new_lines, warnings, applied = [], [], []
        for ln_def, line in zip(rec["lines"], orig_lines):
            s = chosen_subs.get(ln_def["id"])
            if not s:
                new_lines.append(line); continue
            repl, warns = calc.apply_substitution(line, facts[line.ing_id], facts, s, line)
            warnings += warns
            if repl:
                new_lines += repl
                applied.append({"line_id": ln_def["id"], "from": line.ing_id, "substitution": s["id"], "to": [r.ing_id for r in repl]})
            else:
                new_lines.append(line)
        dedupe: dict[tuple, calc.Line] = {}
        for l in new_lines:                                    # same ingredient twice (e.g. water from two substitutions): add amounts
            k = (l.ing_id, l.unit, l.optional)
            if k in dedupe:
                dedupe[k] = calc.Line(l.ing_id, l.ing_name, dedupe[k].amount + l.amount, l.unit, l.optional, dedupe[k].note, dedupe[k].substituted_for)
            else:
                dedupe[k] = l
        new_lines = list(dedupe.values())
        fits = (lambda p, ing: product_fits(p, req.avoid, ing)) if req.avoid else None
        base_nut, base_cost = calc.nutrition(orig_lines, facts, req.servings), calc.cost(orig_lines, facts, req.products, today, fits)
        nut, cst = (calc.nutrition(new_lines, facts, req.servings), calc.cost(new_lines, facts, req.products, today, fits)) if applied else (base_nut, base_cost)
        names = {i: f["ingredient"]["name"] for i, f in facts.items()}
        ctx_names = {r["id"]: r["name"] for r in a._rows("MATCH (x:CulinaryContext) RETURN x.id AS id, x.name AS name", purpose="Culinary context names")}
        out_lines = []
        for l in new_lines:
            g, why = calc.grams_of(l, facts[l.ing_id])
            out_lines.append({"ingredient_id": l.ing_id, "name": names[l.ing_id], "amount": round(l.amount, 2), "unit": l.unit, "grams": None if g is None else round(g, 1), "grams_note": why,
                              "optional": l.optional, "preparation": l.note if not l.substituted_for else "", "substituted_for": l.substituted_for, "substitution_note": l.note if l.substituted_for else ""})
        dl = diet_and_allergens(new_lines, facts)
        rule_conflicts = []
        for l in new_lines:
            ia = set(facts[l.ing_id]["ingredient"].get("allergens", []))
            hit = [r for r in req.avoid if (r in ia) or (r == "lactose" and "milk" in ia)]
            if hit and not l.optional:
                rule_conflicts.append({"ingredient_id": l.ing_id, "name": names[l.ing_id], "rules": hit})
        sub_options = {lid: [explain_sub(s, names, ctx_names) for s in items] for lid, items in subs_by_line.items() if items}
        highlight_nodes = [recipe_id] + sorted({l.ing_id for l in new_lines}) + [s["id"] for s in chosen_subs.values()] + [src["id"] for s in chosen_subs.values() for src in s["sources"]]
        return {"recipe": {"id": rec["id"], "title": rec["title"], "original_servings": rec["servings"], "minutes": rec.get("minutes"), "contexts": rec["contexts"], "instructions": rec.get("instructions", []), "status": rec.get("status", "seed")},
                "servings": req.servings, "lines": out_lines, "applied_substitutions": applied, "rule_conflicts": rule_conflicts, "avoid": req.avoid, "substitution_options": sub_options, "swap_lines": {l["id"]: {"ingredient_id": l["ing"], "name": l["ing_name"]} for l in rec["lines"] if l["id"] in sub_options}, **dl,
                "nutrition": nut, "cost": cst,
                "baseline": {"nutrition": base_nut["per_serving"], "consumed_eur": base_cost["consumed_eur"], "checkout_eur": base_cost["checkout_eur"], "cost_complete": base_cost["complete"], "nutrition_complete": base_nut["complete"]} if applied else None,
                "warnings": warnings, "calculation_version": CALC_VERSION, "dataset": "foodgraph-seed-2026-12-01",
                "source_ids": ["src_ciqual", "src_off", "src_openprices"] + sorted({src["id"] for s in chosen_subs.values() for src in s["sources"]}),
                "highlight": {"nodes": highlight_nodes}}

    # ---- endpoints ------------------------------------------------------------------------
    @app.get("/health")
    async def health():
        def probe(ctx: Ctx):
            return {"api": "up", "graph": "ok" if ctx.adapter.ping() else "unavailable", "calculation_version": CALC_VERSION}
        return await on_graph(probe)

    @app.get("/v1/stats")
    async def stats(x_workspace: str | None = Header(None)):
        return await on_graph(lambda c: {**c.adapter.stats(), "workspace": c.workspace, "role": c.role}, x_workspace)

    @app.post("/v1/demo/session")
    async def demo_session(request: Request):
        rate("session:" + (request.client.host if request.client else "x"), int(os.environ.get("FOODGRAPH_SESSIONS_PER_MINUTE") or 20), 60)
        def run(_c):
            ws, token = state["ws"].create()
            return {"workspace_id": ws, "token": token, "role": "contributor", "note": "Isolated copy of the graph. Your writes stay here. Reset deletes them."}
        return await on_graph(run)

    @app.post("/v1/demo/role")
    async def demo_role(role: str, x_workspace: str = Header(...)):
        if role not in ("contributor", "reviewer"):
            raise HTTPException(422, "role must be contributor or reviewer")
        def run(_c):
            try:
                return {"token": state["ws"].mint(x_workspace, role), "role": role}
            except AuthError as exc:
                raise HTTPException(401, str(exc))
        return await on_graph(run)

    @app.post("/v1/demo/reset")
    async def demo_reset(x_workspace: str = Header(...)):
        def run(c: Ctx):
            need_write(c)
            state["ws"].reset(c.workspace)
            state["jobs"] = {k: v for k, v in state["jobs"].items() if v["workspace"] != c.workspace}
            return {"reset": True}
        return await on_graph(run, x_workspace)

    @app.get("/v1/ingredients")
    async def ingredients(q: str = "", x_workspace: str | None = Header(None)):
        def run(c: Ctx):
            if not q.strip():
                return {"ingredients": [{"id": i["id"], "name": i["name"], "category": i["category"], "status": i.get("status")} for i in c.adapter.ingredients()]}
            found = c.adapter.resolve(q)
            return {"query": q, "matches": found, "found": bool(found), "note": "" if found else "Not in the graph. You can discover it from external sources or add a draft."}
        return await on_graph(run, x_workspace, log=True)

    @app.get("/v1/recipes")
    async def recipes(details: bool = False, x_workspace: str | None = Header(None)):
        """All recipes. With details=true, also cost per serving (with whether every price is known), dietary labels and allergens, for the recipe cards."""
        def run(c: Ctx):
            out = []
            for r in c.adapter.recipe_list():
                item = {k: r.get(k) for k in ("id", "title", "servings", "minutes", "cuisine", "status")}
                if details and r.get("status") != "draft":
                    rec = c.adapter.recipe(r["id"])
                    facts = recipe_facts(c.adapter, rec)
                    lines = base_lines(rec, rec["servings"])
                    cst = calc.cost(lines, facts, {}, date.today())
                    item.update(diet_and_allergens(lines, facts), cost_per_serving_eur=round(cst["consumed_eur"] / rec["servings"], 2) if cst["coverage"]["priced"] else None,
                                cost_complete=cst["complete"])
                out.append(item)
            return {"recipes": out}
        return await on_graph(run, x_workspace)

    @app.post("/v1/recipes/search")
    async def recipe_search(req: schemas.SearchRequest, x_workspace: str | None = Header(None)):
        def run(c: Ctx):
            a = c.adapter
            ids, unresolved = [], []
            for it in req.pantry:
                if it.id:
                    ids.append(it.id)
                elif it.text:
                    m = a.resolve(it.text)
                    if m and m[0]["match"] == "exact":
                        ids.append(m[0]["id"])
                    else:
                        unresolved.append({"text": it.text, "candidates": m})
            pantry = sorted(set(ids) | (set(STAPLES) if req.assume_staples else set()))
            rows = [r for r in a.search_recipes(pantry, 40) if set(r["matched"]) - set(STAPLES)]      # staples alone never make a match
            today, out = date.today(), []
            subs_all = a.substitutions_for(sorted({m for r in rows for m in r["missing"]}), ("approved",))
            avoid_codes = sorted({"milk" if x == "lactose" else x for x in req.exclude_allergens})   # lactose comes from milk
            blocked = a.recipes_with_allergens([r["id"] for r in rows], avoid_codes) if avoid_codes else set()
            for r in rows:
                rec = a.recipe(r["id"])
                facts = recipe_facts(a, rec)
                lines = base_lines(rec, rec["servings"])
                dl = diet_and_allergens(lines, facts)
                if req.max_minutes and (rec.get("minutes") or 0) > req.max_minutes:
                    continue
                if req.dietary and not all(d in dl["dietary_labels"] or (d == "vegetarian" and "vegan" in dl["dietary_labels"]) for d in req.dietary):
                    continue
                if r["id"] in blocked:                         # decided in the graph: a required ingredient -CONTAINS_ALLERGEN-> an allergen you avoid
                    continue
                cst = calc.cost(lines, facts, {}, today)
                per_serv = round(cst["consumed_eur"] / rec["servings"], 2)
                if req.max_cost_per_serving and cst["coverage"]["priced"] and per_serv > req.max_cost_per_serving:
                    continue
                names = {i: f["ingredient"]["name"] for i, f in facts.items()}
                ctxs = set(rec["contexts"]) | {c for ln in rec["lines"] for c in ln["ctx"]}
                swap = []
                for m in r["missing"]:
                    for s in subs_all:
                        if s["ingredient"] == m and set(s["contexts"]) & ctxs and all(rp["ing"] in pantry for rp in s["replacements"]):
                            swap.append({"missing": m, "missing_name": names[m], "use": [rp["name"] for rp in s["replacements"]], "substitution_id": s["id"]})
                out.append({"id": rec["id"], "title": rec["title"], "servings": rec["servings"], "minutes": rec.get("minutes"), "coverage": round(r["coverage"], 2),
                            "matched": [names[i] for i in r["matched"]], "missing": [{"id": i, "name": names[i]} for i in r["missing"]], "could_substitute": swap, **dl,
                            "cost_per_serving_eur": per_serv if cst["coverage"]["priced"] else None, "cost_complete": cst["complete"],
                            "why": f"{len(r['matched'])} of {len(r['required'])} required ingredients are in your pantry"})
            return {"pantry": pantry, "unresolved": unresolved, "results": out, "note": "Staples (salt, water) are assumed unless you turn that off. Cost is the consumed part of cheapest matching products, from dated observations."}
        return await on_graph(run, x_workspace, log=True)

    @app.get("/v1/recipes/{recipe_id}")
    async def recipe_detail(recipe_id: str, x_workspace: str | None = Header(None)):
        return await on_graph(lambda c: compute(c, recipe_id, schemas.CalcRequest(servings=c.adapter.recipe(recipe_id)["servings"])), x_workspace, log=True)

    @app.post("/v1/recipes/{recipe_id}/calculate")
    async def recipe_calculate(recipe_id: str, req: schemas.CalcRequest, x_workspace: str | None = Header(None)):
        return await on_graph(lambda c: compute(c, recipe_id, req), x_workspace, log=True)

    @app.get("/v1/ingredients/{ingredient_id}/substitutions")
    async def ingredient_subs(ingredient_id: str, recipe_id: str | None = None, x_workspace: str | None = Header(None)):
        def run(c: Ctx):
            subs = c.adapter.substitutions_for([ingredient_id], ("approved", "pending", "rejected"))
            ctxs = set()
            if recipe_id:
                rec = c.adapter.recipe(recipe_id)
                ctxs = set(rec["contexts"]) | {x for ln in rec["lines"] for x in ln["ctx"]}
            return {"ingredient_id": ingredient_id, "substitutions": [{**explain_sub({**s, "valid_here": bool(ctxs & set(s["contexts"]))}, {}, c.adapter.context_names()), "id": s["id"]} for s in subs],
                    "note": "A substitute is valid only for the contexts listed. Pending and rejected proposals are never used in default calculations."}
        return await on_graph(run, x_workspace, log=True)

    @app.get("/v1/products")
    async def products(q: str, x_workspace: str | None = Header(None)):
        def run(c: Ctx):
            rows = c.adapter._rows("MATCH (p:Product) WHERE toLower(p.name) CONTAINS $q OR p.barcode = $raw RETURN properties(p) AS p ORDER BY p.name LIMIT 20", {"q": q.lower().strip(), "raw": q.strip()}, "Search products by name or barcode")
            return {"products": [{k: r["p"].get(k) for k in ("barcode", "name", "brand", "quantity_text")} for r in rows], "found": bool(rows)}
        return await on_graph(run, x_workspace, log=True)

    @app.get("/v1/products/{barcode}")
    async def product_detail(barcode: str, x_workspace: str | None = Header(None)):
        def run(c: Ctx):
            a = c.adapter
            rows = a._rows("MATCH (p:Product {barcode:$b}) OPTIONAL MATCH (p)-[:INSTANCE_OF]->(i:Ingredient) OPTIONAL MATCH (p)-[:HAS_ORIGIN_CLAIM]->(o:OriginClaim) RETURN properties(p) AS p, i.id AS iid, i.name AS iname, collect(properties(o)) AS origins", {"b": barcode}, "Load the product with its ingredient and origin claims")
            if not rows:
                raise NotFound(barcode)
            p = dict(rows[0]["p"])
            facts = a.ingredient_facts([rows[0]["iid"]]) if rows[0]["iid"] else {}
            prod = next((x for x in facts.get(rows[0]["iid"], {"products": []})["products"] if x["barcode"] == barcode), None)
            price = calc.product_price(prod, date.today()) if prod else None
            alts = []
            if rows[0]["iid"]:
                for x in facts[rows[0]["iid"]]["products"]:
                    if x["barcode"] != barcode:
                        pr = calc.product_price(x, date.today())
                        alts.append({"barcode": x["barcode"], "name": x["name"], "brand": x.get("brand"), "pack": f"{x['package_quantity']:g} {x['package_unit']}", "price": pr["price"] if pr else None, "price_per_unit": round(pr["price"] / x["package_quantity"] * (1000 if x["package_unit"] != "unit" else 1), 2) if pr and x.get("package_quantity") else None})
            origins = [{"text": o["text"], "origin_type": o["origin_type"], "status": o["status"], "observed_at": o["observed_at"], "precision": "free text as declared; not verified"} for o in rows[0]["origins"] if o]
            label_kcal, ref = p.get("kcal_100"), None
            if rows[0]["iid"] and facts[rows[0]["iid"]]["profile"]:
                ref = facts[rows[0]["iid"]]["profile"]["values"].get("kcal")
            flags = []
            if label_kcal is not None and ref and abs(label_kcal - ref) / ref > 0.25:
                flags.append(f"Declared energy ({label_kcal:g} kcal/100 g) differs from the generic {rows[0]['iname']} profile ({ref:g}): both are shown; check the label.")
            return {"product": p, "ingredient": {"id": rows[0]["iid"], "name": rows[0]["iname"]}, "price": price, "observations": sorted((prod or {}).get("observations", []), key=lambda o: o["date"]), "history_note": "All stored observations for this product, oldest first. Gaps are missing data, not stable prices.", "origins": origins,
                    "origin_note": "Origin is shown only when declared on the label (Open Food Facts). Unknown is shown as unknown.", "alternatives": sorted(alts, key=lambda x: (x["price_per_unit"] is None, x["price_per_unit"] or 0)), "data_flags": flags,
                    "allergens": {"declared": p.get("allergens") or [], "traces": p.get("traces") or [], "label_data_present": bool(p.get("allergens_declared")), "warning": "Unknown is not safe: check the package."},
                    "additives": [{"code": a.upper(), "class": additive_class(a), "colour": is_colour(a)} for a in p.get("additives") or []], "additives_note": "Classes are approximate, from the E-number range. No additives listed means none were recorded, not that none exist.",
                    "labels": {"lactose_free": bool(p.get("lactose_free_label")), "colourings_free": bool(p.get("colourings_free_label"))}}
        return await on_graph(run, x_workspace, log=True)

    @app.get("/v1/graph/connect")
    async def graph_connect(a: str = Query(..., min_length=1, max_length=80), b: str = Query(..., min_length=1, max_length=80), x_workspace: str | None = Header(None)):
        """What connects two things: Relate's ALL SHORTEST over the knowledge relationships, through reviewed nodes only."""
        rate("connect:" + (x_workspace or "anon")[:80], 60)
        return await on_graph(lambda c: c.adapter.connection(a, b), x_workspace, log=True)

    @app.get("/v1/allergens")
    async def allergens(x_workspace: str | None = Header(None)):
        return await on_graph(lambda c: {"allergens": c.adapter._rows("MATCH (a:Allergen) RETURN a.id AS id, a.code AS code, a.name AS name ORDER BY a.name", purpose="The 14 EU allergens")}, x_workspace)

    @app.get("/v1/sources/impact")
    async def sources_with_swaps(x_workspace: str | None = Header(None)):
        return await on_graph(lambda c: {"sources": c.adapter.swap_sources()}, x_workspace)

    @app.get("/v1/sources/{source_id}/impact")
    async def source_impact(source_id: str, x_workspace: str | None = Header(None)):
        """What if this source were wrong? Read-only: the swaps that would lose their only source and the recipes that would stop offering them."""
        return await on_graph(lambda c: c.adapter.source_impact(source_id), x_workspace, log=True)

    @app.get("/v1/graph/{node_id}")
    async def graph_node(node_id: str, limit: int = 40, x_workspace: str | None = Header(None)):
        return await on_graph(lambda c: c.adapter.neighborhood(node_id, max(5, min(limit, 80))), x_workspace, log=True)

    # ---- read-only Cypher console ------------------------------------------------------------------
    @app.get("/v1/cypher/examples")
    async def cypher_examples():
        return {"examples": [{"title": t, "params": p, "query": q} for t, p, q in CYPHER_EXAMPLES],
                "limits": {"max_rows": CONSOLE_MAX_ROWS, "timeout_s": CONSOLE_TIMEOUT_S}}

    @app.post("/v1/cypher")
    async def cypher(req: schemas.CypherRequest, x_workspace: str | None = Header(None)):
        """Your own Cypher, read-only, on your sandbox (so it sees the swaps you approved) or on the shared seed without a session."""
        rate("cypher:" + (x_workspace or "anon")[:80], 30)
        def run(c: Ctx):
            out = run_console(c.adapter, req.query, req.params, CONSOLE_MAX_ROWS, CONSOLE_TIMEOUT_S, rollback=c.writable)
            return {**out, "graph_of": "your sandbox" if c.workspace else "the shared reference graph",
                    "limits": {"max_rows": CONSOLE_MAX_ROWS, "timeout_s": CONSOLE_TIMEOUT_S}}
        return await on_graph(run, x_workspace)

    # ---- discovery (on-demand enrichment) -------------------------------------------------------
    @app.post("/v1/discoveries")
    async def discover(req: schemas.DiscoveryRequest, x_workspace: str | None = Header(None)):
        q = req.query.strip()
        def local(c: Ctx):
            need_write(c)
            return c.adapter.resolve(q)
        found = await on_graph(local, x_workspace, log=True)
        exact = [f for f in found if f["match"] == "exact"]
        job = {"id": "job_" + uuid.uuid4().hex[:10], "workspace": resolve_ctx_ws(x_workspace), "query": q, "entity_type": req.entity_type, "status": "searching", "candidates": [], "providers": [], "local_matches": found}
        if exact:
            job.update(status="confirmed", note="Already in the graph; nothing to import.", existing=exact[0])
            state["jobs"][job["id"]] = job
            return public_job(job)
        rate("disc:" + (job["workspace"] or "x"), 12, 60)
        loop = asyncio.get_running_loop()
        results: list[providers.ProviderResult] = []
        if req.entity_type == "product" or re.fullmatch(r"\d{8,14}", q):
            if re.fullmatch(r"\d{8,14}", q):
                results.append(await loop.run_in_executor(None, providers.off_product, q, fetch))
            else:
                results.append(await loop.run_in_executor(None, providers.off_search, q, fetch))
        else:
            wd = await loop.run_in_executor(None, providers.wikidata_labels, q, fetch)
            terms = [q] + [x["fr_label"] for x in wd.candidates if x.get("fr_label")]
            results.append(await loop.run_in_executor(None, providers.search_ciqual, terms))
            results.append(wd)
        cands = []
        for r in results:
            job["providers"].append({"provider": r.provider, "status": r.status, "error": r.error, "cached": r.cached})
            if r.provider != "wikidata":
                cands += r.candidates
        for cnd in cands:
            cnd["candidate_id"] = "cand_" + hashlib.sha1(cnd["external_id"].encode()).hexdigest()[:12]
        wd_ev = next((r.candidates for r in results if r.provider == "wikidata"), [])
        job["identity_evidence"] = wd_ev[:3]
        job["candidates"] = cands
        failed = [p for p in job["providers"] if p["status"] == "failed"]
        job["status"] = "candidates_found" if cands and not failed else "partial_failure" if cands else "failed" if failed else "no_match"
        job["note"] = {"no_match": "No source knows this. You can add a draft: unknown values stay unknown.", "failed": "A provider is unavailable, so this is NOT a confirmed no-match. Retry or add a draft.",
                       "partial_failure": "Some providers failed; the candidates shown come from the others.", "candidates_found": "Choose the exact food. Nothing is added until you confirm."}[job["status"]]
        state["jobs"][job["id"]] = job
        return public_job(job)

    def resolve_ctx_ws(token: str | None) -> str | None:
        if not token:
            return None
        try:
            return state["ws"].verify(token)[0]
        except AuthError:
            raise HTTPException(401, "invalid session token")

    def public_job(job: dict) -> dict:
        return {k: v for k, v in job.items() if k != "workspace"}

    @app.get("/v1/discoveries/{job_id}")
    async def discovery_status(job_id: str, x_workspace: str | None = Header(None)):
        job = state["jobs"].get(job_id)
        if not job or job["workspace"] != resolve_ctx_ws(x_workspace):
            raise HTTPException(404, "unknown discovery job")
        return public_job(job)

    @app.post("/v1/discoveries/{job_id}/confirm")
    async def discovery_confirm(job_id: str, req: schemas.ConfirmRequest, x_workspace: str = Header(...)):
        job = state["jobs"].get(job_id)
        if not job or job["workspace"] != resolve_ctx_ws(x_workspace):
            raise HTTPException(404, "unknown discovery job")
        cand = next((c for c in job["candidates"] if c["candidate_id"] == req.candidate_id), None)
        if cand is None:
            raise HTTPException(422, "candidate not issued by this job")
        key = (job["workspace"], req.idempotency_key)
        if key in state["confirmed"]:
            return state["confirmed"][key]
        def run(c: Ctx):
            need_write(c)
            res = persist_candidate(c, cand, req.ingredient_id, job["query"])
            job["status"] = "confirmed"
            return res
        res = await on_graph(run, x_workspace, log=True)
        state["confirmed"][key] = res
        return res

    def persist_candidate(c: Ctx, cand: dict, ingredient_id: str | None, query: str) -> dict:
        a = c.adapter
        if cand["provider"] == "ciqual":
            code = cand["external_id"].split(":")[1]
            iid = "ing_ext_" + code
            stm = [
                ("MERGE (x:ExternalIdentity {id:$eid}) SET x.name=$eid, x.provider='ciqual', x.external_id=$code", {"eid": cand["external_id"], "code": code}),
                ("MERGE (i:Ingredient {id:$id}) ON CREATE SET i.name=$name, i.category='discovered', i.aliases=$al, i.dietary=[], i.allergens=[], i.status='pending_review', i.original_query=$q, i.created_at=$at, i.workspace=$ws", {"id": iid, "name": cand["name"], "al": [query], "q": query, "at": time.strftime("%Y-%m-%d"), "ws": c.workspace}),
                ("MATCH (i:Ingredient {id:$id}), (x:ExternalIdentity {id:$eid}) MERGE (i)-[:HAS_IDENTITY]->(x)", {"id": iid, "eid": cand["external_id"]}),
                ("MERGE (p:NutritionProfile {id:$pid}) SET p.name=$pn, p.basis_g=100, p.preparation_state='as listed in CIQUAL', p.ciqual_code=$code, p.values=$v, p.texts=$t",
                 {"pid": "nut_" + iid, "pn": "CIQUAL: " + cand["name"], "code": code, "v": json.dumps(cand["values"]), "t": json.dumps(cand["texts"])}),
                ("MATCH (i:Ingredient {id:$id}), (p:NutritionProfile {id:$pid}), (s:Source {id:'src_ciqual'}) MERGE (i)-[:HAS_PROFILE]->(p) MERGE (p)-[:SUPPORTED_BY]->(s)", {"id": iid, "pid": "nut_" + iid}),
            ]
            a._write(stm)
            return {"created": "ingredient", "id": iid, "status": "pending_review", "name": cand["name"], "note": "Added to YOUR demo workspace. Density, unit weight, price and allergens are unknown; recipes can use it with partial totals."}
        if cand["provider"] == "openfoodfacts":
            code = cand["barcode"]
            stm = [("MERGE (p:Product {barcode:$b}) ON CREATE SET p.id=$id, p.name=$n, p.brand=$br, p.package_quantity=$pq, p.package_unit=$pu, p.quantity_text=$qt, p.kcal_100=$kcal, p.protein_100=$prot, p.carbs_100=$carbs, p.fat_100=$fat, p.allergens=$al, p.allergens_declared=$ad, p.retrieved=$at, p.status='pending_review', p.source_note='discovered live'",
                    {"b": code, "id": "prod_" + code, "n": cand["name"], "br": cand.get("brand", ""), "pq": float(cand["package_quantity"]) if cand.get("package_quantity") else None, "pu": "ml" if cand.get("package_unit") in ("ml", "l", "cl") else "g", "qt": cand.get("quantity_text", ""),
                     "kcal": cand.get("kcal_100"), "prot": cand.get("protein_100"), "carbs": cand.get("carbs_100"), "fat": cand.get("fat_100"), "al": cand.get("allergens", []), "ad": bool(cand.get("allergens")), "at": time.strftime("%Y-%m-%d")}),
                   ("MATCH (p:Product {barcode:$b}), (s:Source {id:'src_off'}) MERGE (p)-[:SUPPORTED_BY]->(s)", {"b": code})]
            if ingredient_id:
                stm.append(("MATCH (p:Product {barcode:$b}), (i:Ingredient {id:$i}) MERGE (p)-[:INSTANCE_OF]->(i)", {"b": code, "i": ingredient_id}))
            for al in sorted({ALLERGEN_ALIAS.get(x, x) for x in cand.get("allergens", [])} & set(ALLERGENS)):    # the label's allergens, as relationships too
                stm.append(("MATCH (p:Product {barcode:$b}), (a:Allergen {id:$a}) MERGE (p)-[:DECLARES_ALLERGEN]->(a)", {"b": code, "a": "allergen_" + al}))
            a._write(stm)
            try:
                prices = providers.open_prices(code, fetch)[:12]
            except providers.ProviderError:
                prices = None
            added = 0
            for x in prices or []:
                sid = "store_" + re.sub(r"[^a-z0-9]+", "_", (x["store"] + "_" + x["city"]).lower()).strip("_")[:60] if x["store"] else "store_unknown"
                a._write([("MERGE (s:Store {id:$id}) SET s.name=$n, s.city=$c, s.country='FR'", {"id": sid, "n": x["store"] or "Store not named", "c": x["city"]}),
                          ("MERGE (o:PriceObservation {id:$id}) SET o.name=$nm, o.amount=$a, o.currency='EUR', o.observed_at=$d, o.discounted=$disc, o.source_id='src_openprices'", {"id": f"price_{x['id']}", "nm": f"{x['price']} EUR on {x['date']}", "a": float(x["price"]), "d": x["date"], "disc": x["discounted"]}),
                          ("MATCH (p:Product {barcode:$b}), (o:PriceObservation {id:$id}), (s:Store {id:$s}) MERGE (p)-[:HAS_PRICE]->(o) MERGE (o)-[:OBSERVED_AT]->(s)", {"b": code, "id": f"price_{x['id']}", "s": sid})])
                added += 1
            return {"created": "product", "id": "prod_" + code, "barcode": code, "status": "pending_review", "prices_added": added, "prices_status": "unavailable (provider failed)" if prices is None else ("none observed in France" if not added else "added"),
                    "mapped_to_ingredient": ingredient_id, "note": "Added to YOUR demo workspace. A product's nutrition is not copied into an ingredient profile without a reviewed mapping."}
        raise HTTPException(422, "unsupported provider")

    @app.post("/v1/ingredients/drafts")
    async def ingredient_draft(req: schemas.DraftIngredient, x_workspace: str = Header(...)):
        def run(c: Ctx):
            need_write(c)
            iid = "ing_draft_" + hashlib.sha1((c.workspace + fold(req.name)).encode()).hexdigest()[:8]
            if not re.fullmatch(r"(https://[^\s]+)?", req.source_url):
                raise ValueError("source_url must be an https link (it is stored, never fetched)")
            c.adapter._write([("MERGE (i:Ingredient {id:$id}) ON CREATE SET i.name=$n, i.category=$cat, i.aliases=[], i.dietary=[], i.allergens=[], i.status='pending_review', i.note=$note, i.source_url=$u, i.created_at=$at, i.workspace=$ws",
                               {"id": iid, "n": req.name.strip(), "cat": req.category, "note": req.note, "u": req.source_url, "at": time.strftime("%Y-%m-%d"), "ws": c.workspace})])
            return {"created": "ingredient", "id": iid, "status": "pending_review", "unknown": ["nutrition", "price", "origin", "allergens", "density"], "note": "Manual draft. Nothing was invented: every unknown stays unknown."}
        return await on_graph(run, x_workspace, log=True)

    @app.post("/v1/recipes/drafts")
    async def recipe_draft(req: schemas.DraftRecipe, x_workspace: str = Header(...)):
        def run(c: Ctx):
            need_write(c)
            rate("recipe:" + c.workspace, 10, 60)
            ids = sorted({l.ingredient_id for l in req.lines})
            known = {i["id"] for i in c.adapter.ingredients()}
            missing = [i for i in ids if i not in known]
            if missing:
                raise ValueError(f"unknown ingredient(s): {', '.join(missing)}; resolve or draft them first")
            ctx_ok = {r["id"] for r in c.adapter._rows("MATCH (x:CulinaryContext) RETURN x.id AS id", purpose="Valid culinary contexts")}
            if not set(req.context_ids) <= ctx_ok:
                raise ValueError("unknown culinary context")
            rid = "rec_user_" + hashlib.sha1((c.workspace + req.title + str(time.time())).encode()).hexdigest()[:8]
            c.adapter.create_recipe_draft(rid, {"title": req.title.strip(), "servings": req.servings, "minutes": req.minutes, "instructions": [x[:300] for x in req.instructions],
                                                "context_ids": req.context_ids, "lines": [l.model_dump() for l in req.lines]})
            return {"id": rid, "status": "draft", "note": "Saved in your workspace. Totals show their coverage: ingredients without data are flagged, never counted as zero."}
        return await on_graph(run, x_workspace, log=True)

    # ---- community -------------------------------------------------------------------------------
    @app.post("/v1/contributions")
    async def contribute(req: schemas.ContributionRequest, x_workspace: str = Header(...)):
        def run(c: Ctx):
            need_write(c)
            rate("contrib:" + c.workspace, 10, 60)
            facts = c.adapter.ingredient_facts([req.ingredient_id] + [r.ingredient_id for r in req.replacements])
            for i in [req.ingredient_id] + [r.ingredient_id for r in req.replacements]:
                if i not in facts:
                    raise ValueError(f"unknown ingredient {i}")
            for r in req.replacements:
                if (r.ml_per_unit is None) == (r.volume_ratio is None):
                    raise ValueError("give either ml_per_unit (per whole unit, e.g. per egg) or volume_ratio, not both")
            ctx_ok = {r["id"] for r in c.adapter._rows("MATCH (x:CulinaryContext) RETURN x.id AS id", purpose="Valid culinary contexts")}
            if not set(req.context_ids) <= ctx_ok:
                raise ValueError("unknown culinary context")
            new_sources, source_ids = [], []
            if req.source_url:
                u = urlparse(req.source_url)
                if u.scheme != "https" or not u.netloc:
                    raise ValueError("source_url must be an https link (it is stored, never fetched)")
                sid = "src_user_" + hashlib.sha1(req.source_url.encode()).hexdigest()[:8]
                new_sources.append({"id": sid, "title": req.source_title or u.netloc, "url": req.source_url}); source_ids.append(sid)
            cid = "contribution_" + uuid.uuid4().hex[:8]
            sub_id = "sub_user_" + uuid.uuid4().hex[:8]
            nm = lambda i: facts[i]["ingredient"]["name"]
            c.adapter.create_contribution({"id": cid, "substitution_id": sub_id, "name": f"Substitute {nm(req.ingredient_id)} with " + " + ".join(nm(r.ingredient_id) for r in req.replacements), "function": req.function, "limitations": req.limitations,
                                          "ingredient": req.ingredient_id, "replacements": [{"ing": r.ingredient_id, "ml_per_unit": r.ml_per_unit, "volume_ratio": r.volume_ratio, "note": r.note} for r in req.replacements],
                                          "contexts": req.context_ids, "source_ids": source_ids, "new_sources": new_sources, "author": c.user, "note": req.note, "label": "User proposal"})
            return {"contribution_id": cid, "substitution_id": sub_id, "status": "pending", "note": "Pending: shown as a dashed edge in the graph and excluded from recommendations until a different reviewer approves it."}
        return await on_graph(run, x_workspace, log=True)

    @app.get("/v1/contributions")
    async def contributions(status: str | None = None, x_workspace: str | None = Header(None)):
        def run(c: Ctx):
            items = c.adapter.contributions([status] if status else None)
            for it in items:
                it["reviews"] = c.adapter.reviews(it["id"])
                subs = c.adapter._rows("MATCH (i:Ingredient)-[:HAS_SUBSTITUTION]->(s:Substitution {id:$s}) RETURN i.name AS ing, s.function AS fn, s.limitations AS lim", {"s": it["substitution_id"]}, "Load the proposed substitution")
                it["summary"] = subs[0] if subs else {}
                it["replacements"] = c.adapter._rows("MATCH (s:Substitution {id:$s})-[r:REPLACEMENT]->(j:Ingredient) RETURN j.name AS name, r.ml_per_unit AS ml_per_unit, r.volume_ratio AS volume_ratio, r.note AS note ORDER BY r.idx", {"s": it["substitution_id"]}, "Load replacements")
                it["contexts"] = [r["n"] for r in c.adapter._rows("MATCH (s:Substitution {id:$s})-[:VALID_FOR]->(x:CulinaryContext) RETURN x.name AS n", {"s": it["substitution_id"]}, "Load contexts")]
                it["sources"] = [dict(r["p"]) for r in c.adapter._rows("MATCH (s:Substitution {id:$s})-[:SUPPORTED_BY]->(e:Source) RETURN properties(e) AS p", {"s": it["substitution_id"]}, "Load evidence")]
            return {"contributions": items, "viewer": {"role": c.role, "user": c.user}}
        return await on_graph(run, x_workspace, log=True)

    @app.post("/v1/contributions/{cid}/reviews")
    async def review(cid: str, req: schemas.ReviewRequest, x_workspace: str = Header(...)):
        def run(c: Ctx):
            need_write(c, "reviewer")
            contrib = c.adapter.contribution(cid)
            if contrib["status"] not in ("pending", "changes_requested"):
                raise ValueError(f"this contribution is already {contrib['status']}")
            if contrib.get("author") == c.user:
                raise HTTPException(403, "no self-approval: a different user must review")
            return c.adapter.review(cid, req.decision, req.rationale, c.user)
        return await on_graph(run, x_workspace, log=True)

    # ---- one-port mode: the built web app is served by the API itself, so running FoodGraph needs Python only ----
    if WEB_DIR.joinpath("index.html").exists():
        from fastapi.staticfiles import StaticFiles
        app.mount("/", StaticFiles(directory=str(WEB_DIR), html=True), name="web")   # mounted last: API routes win
    return _StripApiPrefix(app)


class _StripApiPrefix:
    """The web app calls /api/...; in development Vite's proxy strips the prefix, in one-port mode this does the same.
    Behaves like the wrapped FastAPI app for everything else (TestClient, attribute access)."""

    def __init__(self, inner: FastAPI):
        self.inner = inner

    async def __call__(self, scope, receive, send):
        if scope["type"] in ("http", "websocket") and (scope["path"] == "/api" or scope["path"].startswith("/api/")):
            scope = dict(scope)
            scope["path"] = scope["path"][4:] or "/"
            if scope.get("raw_path"):
                scope["raw_path"] = scope["raw_path"][4:] or b"/"
        await self.inner(scope, receive, send)

    def __getattr__(self, name):
        return getattr(self.inner, name)


def _default() -> FastAPI:
    return create_app()


app = _default()
