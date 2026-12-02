import { useEffect, useState } from "react";
import { api, type Candidate, type Job } from "../api";
import type { Nav } from "../App";
import { NUTRIENT_LABEL, num } from "../ui";

export default function Discover({ nav, initial }: { nav: Nav; initial?: string }) {
  const [q, setQ] = useState(initial ?? "");
  const [type, setType] = useState<"ingredient" | "product">(/^\d{8,14}$/.test(initial ?? "") ? "product" : "ingredient");
  const [job, setJob] = useState<Job | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [done, setDone] = useState<{ id: string; note: string; created: string; prices_status?: string; prices_added?: number } | null>(null);
  const [draftName, setDraftName] = useState("");
  const [mapTo, setMapTo] = useState("");
  const [ings, setIngs] = useState<{ id: string; name: string }[]>([]);
  useEffect(() => { api.ingredients().then((r) => setIngs(r.ingredients ?? [])); }, []);

  const run = async (text = q, t = type) => {
    setBusy(true); setErr(""); setJob(null); setDone(null);
    try { const j = await api.discover(text.trim(), t); setJob(j); setDraftName(text.trim()); } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };
  useEffect(() => { if (initial && initial.length > 1) run(initial, /^\d{8,14}$/.test(initial) ? "product" : "ingredient"); /* eslint-disable-next-line react-hooks/exhaustive-deps */ }, [initial]);

  const confirm = async (c: Candidate) => {
    setBusy(true); setErr("");
    try { const r = await api.confirm(job!.id, c.candidate_id, mapTo || undefined); setDone(r); nav.toast(`${r.created} added to your workspace (pending review)`); } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };
  const draft = async () => {
    setBusy(true); setErr("");
    try { const r = await api.draftIngredient({ name: draftName, category: "other" }); setDone({ id: r.id, note: r.note, created: "draft ingredient" }); nav.toast("Draft added: unknown values stay unknown"); } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };

  return (
    <div className="grid reading">
      <section className="card">
        <h2>Add a food the app does not know</h2>
        <p className="muted small">Type any ingredient or paste a barcode. We look it up in trusted public sources, show what we found, and add nothing until you confirm.</p>
        <form className="searchbar" onSubmit={(e) => { e.preventDefault(); if (q.trim().length > 1) run(); }}>
          <label htmlFor="d-q" className="sr-only">Ingredient or barcode</label>
          <input id="d-q" type="search" placeholder="avocado, plantain, aubergine, or a barcode" value={q} onChange={(e) => setQ(e.target.value)} />
          <select aria-label="What are you looking for" value={type} onChange={(e) => setType(e.target.value as "ingredient" | "product")} style={{ width: "auto" }}><option value="ingredient">Ingredient</option><option value="product">Product</option></select>
          <button className="btn" disabled={busy}>{busy ? "Looking…" : "Look it up"}</button>
        </form>
      </section>
      {err && <div className="err" role="alert">{err}</div>}
      {job && (
        <section className="card" aria-live="polite">
          <div className="row spread"><h3>Result for “{job.query}”</h3><span className={"tag " + (job.status === "candidates_found" || job.status === "confirmed" ? "ok" : "warn")}>{job.status.replace(/_/g, " ")}</span></div>
          <p>{job.note}</p>
          <div className="row">{job.providers.map((p) => <span key={p.provider} className={"tag " + (p.status === "failed" ? "bad" : p.status === "ok" ? "ok" : "")}>{p.provider}: {p.status}{p.error ? ` (${p.error})` : ""}</span>)}</div>
          {job.identity_evidence && job.identity_evidence.length > 0 && (
            <p className="small muted">Identity evidence (Wikidata): {job.identity_evidence.map((e, i) => <span key={e.external_id}>{i ? " · " : ""}<a href={e.url} target="_blank" rel="noreferrer noopener">{e.name}</a>{e.description ? ` (${e.description})` : ""}</span>)}. Several meanings can exist: pick the food you mean.</p>
          )}
          {type === "product" && job.candidates.length > 0 && (
            <div><label htmlFor="map-to">Which ingredient is this product an instance of? (optional)</label>
              <select id="map-to" value={mapTo} onChange={(e) => setMapTo(e.target.value)}><option value="">Not mapped yet</option>{ings.map((i) => <option key={i.id} value={i.id}>{i.name}</option>)}</select>
              <p className="small muted">A product's nutrition is not copied into an ingredient profile without a reviewed mapping.</p></div>
          )}
          <div className="grid cols" style={{ marginTop: 8 }}>
            {job.candidates.map((c) => (
              <article key={c.candidate_id} className="card">
                <b>{c.name}</b>
                <div className="muted small">{c.provider} · {c.external_id}{c.scientific_name ? ` · ${c.scientific_name}` : ""}{c.group ? ` · ${c.group}` : ""}</div>
                {c.values && <ul className="small" style={{ paddingLeft: 18, margin: "6px 0" }}>{Object.entries(c.values).slice(0, 5).map(([k, v]) => <li key={k}>{NUTRIENT_LABEL[k] ?? k}: {num(v, 1)} per 100 g</li>)}</ul>}
                {c.provider === "openfoodfacts" && <div className="small">{c.brand} {c.quantity_text}{c.kcal_100 != null ? ` · ${num(c.kcal_100)} kcal/100 g (declared)` : ""}</div>}
                {c.preparation_note && <p className="small muted">{c.preparation_note}</p>}
                <button className="btn small" disabled={busy || !!done} onClick={() => confirm(c)}>This is it: add it</button>
              </article>
            ))}
          </div>
          {(job.status === "no_match" || job.status === "failed" || job.status === "partial_failure" || job.candidates.length > 0) && !done && (
            <details className="fold" open={job.status === "no_match" || job.status === "failed"}>
              <summary>None of these? Add a manual draft</summary>
              <label htmlFor="draft-name">Name</label>
              <input id="draft-name" type="text" value={draftName} onChange={(e) => setDraftName(e.target.value)} maxLength={80} />
              <p className="small muted">A draft keeps nutrition, price, origin and allergens unknown. Nothing is invented, and recipes that use it show partial totals.</p>
              <button className="btn alt small" disabled={busy || draftName.trim().length < 2} onClick={draft}>Save draft</button>
            </details>
          )}
        </section>
      )}
      {done && (
        <section className="okbox" role="status">
          <b>Added to your workspace:</b> {done.id} ({done.created}). {done.note} {done.prices_status ? `Prices: ${done.prices_status}${done.prices_added ? ` (${done.prices_added})` : ""}.` : ""}
          <div className="row" style={{ marginTop: 8 }}>
            <button className="btn small" onClick={() => nav.go("graph", done.id)}>See it in the graph</button>
            {done.created === "product" && <button className="btn alt small" onClick={() => nav.go("products", done.id.replace("prod_", ""))}>Open product</button>}
          </div>
        </section>
      )}
    </div>
  );
}
