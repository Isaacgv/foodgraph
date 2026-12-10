// Typed client for the FoodGraph API (proxied under /api in dev). The workspace token travels in X-Workspace.
export interface QueryInfo { purpose: string; cypher: string; params: Record<string, unknown>; count: number; rows: number; ms: number }
export interface Source { id: string; title?: string; publisher?: string; url?: string; license?: string; note?: string; retrieved?: string }
export interface Missing { id: string; name: string }
export interface RecipeCard {
  id: string; title: string; servings: number; minutes: number | null; coverage: number; matched: string[]; missing: Missing[];
  could_substitute: { missing: string; missing_name: string; use: string[]; substitution_id: string }[];
  dietary_labels: string[]; contains_allergens: string[]; cost_per_serving_eur: number | null; cost_complete: boolean; why: string; note?: string;
}
export interface SearchResult { pantry: string[]; unresolved: { text: string; candidates: { id: string; name: string }[] }[]; results: RecipeCard[]; note: string; queries: QueryInfo[] }
export interface Replacement { ingredient_id: string; name: string; note: string; ml_per_unit: number | null; volume_ratio: number | null }
export interface SubOption { id: string; status: string; function: string; limitations: string; valid_here: boolean; valid_for: string[]; replacements: Replacement[]; sources: Source[] }
export interface CalcLine { ingredient_id: string; name: string; amount: number; unit: string; grams: number | null; grams_note: string | null; optional: boolean; preparation: string; substituted_for: string | null; substitution_note: string }
export interface Nutrition {
  total: Record<string, number>; per_serving: Record<string, number>; coverage: Record<string, { lines_with_value: number; lines: number }>;
  gaps: { ingredient_id: string; nutrient: string; reason: string }[]; complete: boolean; note: string;
}
export interface CostLine {
  ingredient_id: string; status: "priced" | "unknown" | "not_tracked"; reason?: string; barcode?: string; product?: string; brand?: string; pack?: string; need?: number; need_unit?: string;
  consumed_eur?: number; packs?: number; checkout_eur?: number; chosen_by?: string;
  price?: { price: number; min: number; max: number; n: number; newest: string; age_days: number; old: boolean; stores: string[]; basis: string };
  options?: { barcode: string; name: string; pack: string; price: number }[];
}
export interface Cost { consumed_eur: number; checkout_eur: number; lines: CostLine[]; coverage: { priced: number; lines: number }; complete: boolean; note: string }
export interface Calc {
  recipe: { id: string; title: string; original_servings: number; minutes: number | null; instructions: string[]; contexts: string[]; status?: string };
  servings: number; lines: CalcLine[]; applied_substitutions: { line_id: string; from: string; substitution: string; to: string[] }[];
  substitution_options: Record<string, SubOption[]>; swap_lines: Record<string, { ingredient_id: string; name: string }>; dietary_labels: string[]; contains_allergens: string[]; nutrition: Nutrition; cost: Cost;
  rule_conflicts: { ingredient_id: string; name: string; rules: string[] }[]; avoid: string[];
  baseline: { nutrition: Record<string, number>; consumed_eur: number; checkout_eur: number; cost_complete: boolean; nutrition_complete: boolean } | null;
  warnings: string[]; calculation_version: string; dataset: string; source_ids: string[]; highlight: { nodes: string[] }; queries?: QueryInfo[];
}
export interface CyNode { key: string; labels: string[]; props: Record<string, unknown> }
export interface CyEdge { key: string; type: string; source: string; target: string; props: Record<string, unknown> }
export interface CypherExample { title: string; params: Record<string, unknown>; query: string }
export interface CypherResult { columns: string[]; rows: Record<string, unknown>[]; truncated: boolean; ms: number; graph: { nodes: CyNode[]; edges: CyEdge[] }; graph_of: string; limits: { max_rows: number; timeout_s: number } }
export interface Freshness {
  fetched: string | null; datasets: { name: string; retrieved: string | null }[];
  prices: { total: number; oldest: string | null; newest: string | null; since: string | null; in_the_year_before_fetch: number };
}
export interface PathStep { key: string; id: string; label: string; name: string }
export interface RecipeSummary {
  id: string; title: string; servings: number; minutes: number | null; cuisine: string; status?: string;
  cost_per_serving_eur?: number | null; cost_complete?: boolean; dietary_labels?: string[]; contains_allergens?: string[];
}
export interface SourceImpact {
  source: { id: string; title: string; publisher: string; url: string; kind: string; retrieved: string };
  swaps: { id: string; replaces: string; with: string[]; still_backed_by: string[]; loses_its_only_source: boolean; offered_in: string[] }[];
  summary: { swaps: number; would_lose_only_source: number; still_backed: number; recipes_that_would_stop_offering_a_swap: string[] };
  note: string; queries?: QueryInfo[];
}
export interface Connection {
  from: { id: string; label: string; name: string }; to: { id: string; label: string; name: string }; hops: number | null; max_hops: number;
  paths: { steps: PathStep[]; rels: { type: string; forward: boolean }[]; things: PathStep[]; verbs: string[]; text: string }[];
  graph: { nodes: CyNode[]; edges: CyEdge[] }; queries?: QueryInfo[];
}
export interface GNode { id?: string; barcode?: string; name?: string; _labels: string[]; [k: string]: unknown }
export interface GEdge { type: string; source: string; target: string; props: Record<string, unknown> }
export interface Candidate { candidate_id: string; provider: string; external_id: string; name: string; scientific_name?: string; group?: string; values?: Record<string, number>; texts?: Record<string, string>; barcode?: string; brand?: string; quantity_text?: string; preparation_note?: string; match_score?: number; kcal_100?: number }
export interface Job { id: string; status: string; note: string; query: string; candidates: Candidate[]; providers: { provider: string; status: string; error: string }[]; identity_evidence?: { external_id: string; name: string; description: string; url: string }[]; existing?: { id: string; name: string } }
export interface Contribution {
  id: string; status: string; author: string; created_at?: string; label?: string; note?: string; substitution_id: string; revision: number; reviews: { id: string; decision: string; rationale: string; reviewer: string; created_at: string }[];
  summary: { ing?: string; fn?: string; lim?: string }; replacements: { name: string; ml_per_unit: number | null; volume_ratio: number | null; note: string }[]; contexts: string[]; sources: Source[];
}
export interface ProductDetail {
  product: Record<string, unknown> & { barcode: string; name: string; brand?: string }; ingredient: { id: string | null; name: string | null }; price: { price: number; min: number; max: number; n: number; newest: string; age_days: number; old: boolean; stores: string[]; basis: string } | null;
  observations: { amount: number; date: string; store: string; city: string; discounted: boolean }[]; origins: { text: string; origin_type: string; observed_at: string; precision: string }[]; origin_note: string;
  alternatives: { barcode: string; name: string; brand?: string; pack: string; price: number | null; price_per_unit: number | null }[]; data_flags: string[];
  allergens: { declared: string[]; traces: string[]; label_data_present: boolean; warning: string }; queries?: QueryInfo[];
  additives: { code: string; class: string; colour: boolean }[]; additives_note: string; labels: { lactose_free: boolean; colourings_free: boolean };
}

let token: string | null = sessionStorage.getItem("fg_token");
export const getToken = () => token;
export const setToken = (t: string | null) => { token = t; t ? sessionStorage.setItem("fg_token", t) : sessionStorage.removeItem("fg_token"); };

async function call<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers: Record<string, string> = { ...(init.headers as Record<string, string>) };
  if (token) headers["X-Workspace"] = token;
  if (init.body) headers["content-type"] = "application/json";
  const r = await fetch("/api" + path, { ...init, headers });
  if (!r.ok) {
    let msg = r.statusText;
    try { const j = await r.json(); msg = typeof j.detail === "string" ? j.detail : JSON.stringify(j.detail); } catch { /* keep */ }
    const e = new Error(msg) as Error & { status: number }; e.status = r.status; throw e;
  }
  return r.json() as Promise<T>;
}
const post = <T,>(p: string, b?: unknown) => call<T>(p, { method: "POST", body: b === undefined ? undefined : JSON.stringify(b) });
const qs = (o: Record<string, string>) => "?" + new URLSearchParams(o).toString();

export const api = {
  session: async () => { const s = await post<{ token: string; workspace_id: string }>("/v1/demo/session"); setToken(s.token); return s; },
  role: async (role: string) => { const r = await post<{ token: string }>("/v1/demo/role" + qs({ role })); setToken(r.token); return r; },
  reset: () => post<{ reset: boolean }>("/v1/demo/reset"),
  stats: () => call<{ nodes: Record<string, number>; relationships: number; workspace: string | null; role: string | null; freshness: Freshness }>("/v1/stats"),
  ingredients: (q = "") => call<{ ingredients?: { id: string; name: string; category: string; status?: string }[]; matches?: { id: string; name: string; match: string; score: number }[]; found?: boolean; note?: string; queries?: QueryInfo[] }>("/v1/ingredients" + (q ? qs({ q }) : "")),
  recipes: (details = false) => call<{ recipes: RecipeSummary[] }>("/v1/recipes" + (details ? qs({ details: "true" }) : "")),
  search: (b: object) => post<SearchResult>("/v1/recipes/search", b),
  recipe: (id: string) => call<Calc>(`/v1/recipes/${id}`),
  calc: (id: string, b: object) => post<Calc>(`/v1/recipes/${id}/calculate`, b),
  products: (q: string) => call<{ products: { barcode: string; name: string; brand?: string; quantity_text?: string }[]; found: boolean }>("/v1/products" + qs({ q })),
  product: (b: string) => call<ProductDetail>(`/v1/products/${b}`),
  graph: (id: string, limit = 30) => call<{ nodes: GNode[]; edges: GEdge[]; truncated: boolean; queries?: QueryInfo[] }>(`/v1/graph/${encodeURIComponent(id)}` + qs({ limit: String(limit) })),
  discover: (query: string, entity_type: string) => post<Job>("/v1/discoveries", { query, entity_type }),
  confirm: (job: string, candidate_id: string, ingredient_id?: string) => post<{ created: string; id: string; status: string; note: string; prices_added?: number; prices_status?: string }>(`/v1/discoveries/${job}/confirm`, { candidate_id, idempotency_key: crypto.randomUUID(), ingredient_id }),
  draftIngredient: (b: object) => post<{ id: string; status: string; unknown: string[]; note: string }>("/v1/ingredients/drafts", b),
  draftRecipe: (b: object) => post<{ id: string; status: string; note: string }>("/v1/recipes/drafts", b),
  contributions: () => call<{ contributions: Contribution[]; viewer: { role: string | null; user: string | null } }>("/v1/contributions"),
  contribute: (b: object) => post<{ contribution_id: string; substitution_id: string; status: string; note: string }>("/v1/contributions", b),
  connect: (a: string, b: string) => call<Connection>("/v1/graph/connect" + qs({ a, b })),
  swapSources: () => call<{ sources: { id: string; title: string; publisher: string; swaps: number }[] }>("/v1/sources/impact"),
  sourceImpact: (id: string) => call<SourceImpact>(`/v1/sources/${encodeURIComponent(id)}/impact`),
  allergens: () => call<{ allergens: { id: string; code: string; name: string }[] }>("/v1/allergens"),
  cypherExamples: () => call<{ examples: CypherExample[]; limits: { max_rows: number; timeout_s: number } }>("/v1/cypher/examples"),
  cypher: (query: string, params: Record<string, unknown>) => post<CypherResult>("/v1/cypher", { query, params }),
  review: (id: string, decision: string, rationale: string) => post<{ status: string }>(`/v1/contributions/${id}/reviews`, { decision, rationale }),
};
