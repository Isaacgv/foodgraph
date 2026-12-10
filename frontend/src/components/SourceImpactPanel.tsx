import { useEffect, useState } from "react";
import { api, type SourceImpact } from "../api";
import { QueryPanel } from "./bits";

type Src = { id: string; title: string; publisher: string; swaps: number };

// "What if a source were wrong?": walk back from a Source to the swaps it backs and the recipes that offer them. Read-only.
export default function SourceImpactPanel() {
  const [sources, setSources] = useState<Src[]>([]);
  const [id, setId] = useState("src_purdue_hhs784");
  const [res, setRes] = useState<SourceImpact | null>(null);
  const [err, setErr] = useState("");

  useEffect(() => { api.swapSources().then((r) => setSources(r.sources)).catch(() => undefined); }, []);
  useEffect(() => {
    setErr("");
    api.sourceImpact(id).then(setRes).catch((e) => { setErr((e as Error).message); setRes(null); });
  }, [id]);

  const s = res?.summary;
  return (
    <section className="card impact">
      <h2>What if a source were wrong?</h2>
      <p className="muted small">Every swap rests on pages that were read. Pick one and the graph is walked back: which swaps would lose their <b>only</b> source, and which recipes would stop offering them. Nothing is changed.</p>
      <label className="small">Source
        <select value={id} onChange={(e) => setId(e.target.value)}>
          {sources.length === 0 && <option value={id}>{id}</option>}
          {sources.map((x) => <option key={x.id} value={x.id}>{x.publisher}: {x.title} ({x.swaps} {x.swaps === 1 ? "swap" : "swaps"})</option>)}
        </select>
      </label>
      {err && <div className="err" role="alert">{err}</div>}
      {res && s && (
        <div aria-live="polite">
          <p>
            {s.would_lose_only_source === 0
              ? <><b>No swap depends on this source alone.</b> All {s.swaps} are also backed by another source.</>
              : <><b>{s.would_lose_only_source} of {s.swaps} swaps</b> would lose their only source, and <b>{s.recipes_that_would_stop_offering_a_swap.length} recipes</b> would stop offering one: {s.recipes_that_would_stop_offering_a_swap.join(", ")}.</>}
          </p>
          <ul className="impact-list">
            {res.swaps.map((w) => (
              <li key={w.id}>
                <span className={"tag " + (w.loses_its_only_source ? "bad" : "ok")}>{w.loses_its_only_source ? "only source" : "still backed"}</span>{" "}
                <b>{w.replaces} → {w.with.join(" + ")}</b>
                <div className="small muted">
                  {w.loses_its_only_source ? "No other source backs it." : `Also backed by ${w.still_backed_by.join("; ")}.`}{" "}
                  {w.offered_in.length ? `Offered in ${w.offered_in.length} ${w.offered_in.length === 1 ? "recipe" : "recipes"}: ${w.offered_in.join(", ")}.` : "No recipe offers it today."}
                </div>
              </li>
            ))}
          </ul>
          <QueryPanel queries={res.queries} />
        </div>
      )}
    </section>
  );
}
