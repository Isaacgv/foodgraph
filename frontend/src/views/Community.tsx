import { useCallback, useEffect, useState } from "react";
import { api, type Contribution } from "../api";
import type { Nav } from "../App";
import { QueryPanel, Sources } from "../components/bits";

const CONTEXTS = [
  { id: "ctx_pancake", name: "Pancakes" }, { id: "ctx_crepe", name: "Crêpes" }, { id: "ctx_quick_bread", name: "Cakes, muffins and quick breads" },
  { id: "ctx_batter_baking", name: "Batter baking and griddle cooking" }, { id: "ctx_melted_butter", name: "Butter used melted" },
];
const STATUS_TAG: Record<string, string> = { pending: "warn", approved: "ok", rejected: "bad", changes_requested: "warn" };

export default function Community({ nav }: { nav: Nav }) {
  const [list, setList] = useState<Contribution[]>([]);
  const [queries, setQueries] = useState<import("../api").QueryInfo[] | undefined>();
  const [ings, setIngs] = useState<{ id: string; name: string }[]>([]);
  const [err, setErr] = useState("");
  const load = useCallback(() => api.contributions().then((r) => { setList(r.contributions); setQueries((r as unknown as { queries?: import("../api").QueryInfo[] }).queries); }).catch((e) => setErr(e.message)), []);
  useEffect(() => { load(); api.ingredients().then((r) => setIngs(r.ingredients ?? [])); }, [load]);

  const switchRole = async (role: string) => { await api.role(role); nav.refreshWho(); nav.toast(`You are now the ${role}`); load(); };

  return (
    <div className="grid reading">
      <section className="card">
        <div className="row spread">
          <div><h2>Suggest a swap</h2>
            <p className="muted small" style={{ margin: 0 }}>Know a swap that works? Suggest it with a source. A second person checks it before anyone relies on it. You cannot approve your own suggestion.</p></div>
          <div role="group" aria-label="Your role" className="row">
            <button className={"chip" + (nav.role !== "reviewer" ? " on" : "")} aria-pressed={nav.role !== "reviewer"} onClick={() => switchRole("contributor")}>I am suggesting</button>
            <button className={"chip" + (nav.role === "reviewer" ? " on" : "")} aria-pressed={nav.role === "reviewer"} onClick={() => switchRole("reviewer")}>I am the reviewer</button>
          </div>
        </div>
        <p className="small">In this demo you play both people: switch to Reviewer to act as the second person.</p>
      </section>
      {err && <div className="err" role="alert">{err}</div>}
      <Propose ings={ings} onDone={() => { load(); nav.toast("Proposal saved as pending (dashed in the graph)"); }} />
      <section className="grid">
        <h2>Review queue</h2>
        <p className="muted small" style={{ margin: 0 }}>Suggestions waiting for a decision, and past decisions.</p>
        {list.map((c) => <Item key={c.id} c={c} role={nav.role} nav={nav} reload={load} />)}
        {list.length === 0 && <p className="muted">No proposals yet.</p>}
      </section>
      <QueryPanel queries={queries} />
    </div>
  );
}

function Propose({ ings, onDone }: { ings: { id: string; name: string }[]; onDone: () => void }) {
  const [ing, setIng] = useState("ing_egg"), [rep, setRep] = useState("ing_banana"), [ctx, setCtx] = useState("ctx_pancake");
  const [mode, setMode] = useState<"unit" | "ratio">("unit"), [amount, setAmount] = useState("59");
  const [fn, setFn] = useState("moisture and binding"), [lim, setLim] = useState(""), [url, setUrl] = useState(""), [title, setTitle] = useState("");
  const [err, setErr] = useState(""), [busy, setBusy] = useState(false);
  const submit = async () => {
    setBusy(true); setErr("");
    try {
      await api.contribute({ ingredient_id: ing, replacements: [{ ingredient_id: rep, ...(mode === "unit" ? { ml_per_unit: +amount } : { volume_ratio: +amount }) }], context_ids: [ctx], function: fn, limitations: lim, source_url: url, source_title: title });
      onDone();
    } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };
  return (
    <details className="card" open>
      <summary><b>Suggest a new swap</b></summary>
      <div className="grid cols">
        <div><label htmlFor="c-ing">Replace</label><select id="c-ing" value={ing} onChange={(e) => setIng(e.target.value)}>{ings.map((i) => <option key={i.id} value={i.id}>{i.name}</option>)}</select></div>
        <div><label htmlFor="c-rep">With</label><select id="c-rep" value={rep} onChange={(e) => setRep(e.target.value)}>{ings.map((i) => <option key={i.id} value={i.id}>{i.name}</option>)}</select></div>
        <div><label htmlFor="c-ctx">Valid for</label><select id="c-ctx" value={ctx} onChange={(e) => setCtx(e.target.value)}>{CONTEXTS.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}</select></div>
        <div><label htmlFor="c-mode">How much</label>
          <div className="row"><select id="c-mode" value={mode} onChange={(e) => setMode(e.target.value as "unit" | "ratio")} style={{ width: "auto" }}><option value="unit">ml for each whole item (e.g. per egg)</option><option value="ratio">ratio by volume</option></select>
            <input aria-label="Amount" type="number" min={0.01} step={0.01} value={amount} onChange={(e) => setAmount(e.target.value)} style={{ width: 100 }} /></div></div>
      </div>
      <label htmlFor="c-fn">What it does in the dish</label><input id="c-fn" type="text" value={fn} onChange={(e) => setFn(e.target.value)} maxLength={80} />
      <label htmlFor="c-lim">What changes (taste, texture…)</label><textarea id="c-lim" rows={2} value={lim} onChange={(e) => setLim(e.target.value)} maxLength={400} />
      <div className="grid cols">
        <div><label htmlFor="c-url">Source link (https)</label><input id="c-url" type="text" inputMode="url" placeholder="https://extension.…" value={url} onChange={(e) => setUrl(e.target.value)} /></div>
        <div><label htmlFor="c-title">What the page is</label><input id="c-title" type="text" value={title} onChange={(e) => setTitle(e.target.value)} maxLength={160} /></div>
      </div>
      <p className="small muted">We only save the link, we do not open it. Suggestions without a source are usually rejected.</p>
      {err && <div className="err" role="alert">{err}</div>}
      <button className="btn" disabled={busy} onClick={submit}>Send for review</button>
    </details>
  );
}

function Item({ c, role, nav, reload }: { c: Contribution; role: string | null; nav: Nav; reload: () => void }) {
  const [why, setWhy] = useState("");
  const [err, setErr] = useState("");
  const decide = async (d: string) => {
    setErr("");
    try { await api.review(c.id, d, why); nav.toast(d === "approve" ? "Approved: the graph and recommendations now include it" : d === "reject" ? "Rejected" : "Changes requested"); setWhy(""); reload(); } catch (e) { setErr((e as Error).message); }
  };
  const open = c.status === "pending" || c.status === "changes_requested";
  return (
    <article className={"card" + (open ? " dashed" : "")}>
      <div className="row spread"><b>{c.summary.ing} → {c.replacements.map((r) => r.name).join(" + ")}</b><span className={"tag " + (STATUS_TAG[c.status] ?? "")}>{c.status.replace(/_/g, " ")}</span></div>
      <p className="small muted" style={{ margin: "2px 0" }}>{c.label} · proposed by {c.author} · revision {c.revision}</p>
      <p className="small">Quantity: {c.replacements.map((r) => (r.ml_per_unit ? `${r.ml_per_unit} ml per item` : r.volume_ratio ? `×${r.volume_ratio} by volume` : "?")).join("; ")} · Valid for: {c.contexts.join(", ") || "—"} · Function: {c.summary.fn}</p>
      {c.summary.lim && <p className="small">Trade-offs: {c.summary.lim}</p>}
      {c.note && <p className="small muted">Note: {c.note}</p>}
      <div><span className="small"><b>Evidence:</b></span> <Sources sources={c.sources} /></div>
      {c.reviews.map((r) => <div key={r.id} className="okbox small">Reviewed ({r.decision}) by {r.reviewer}: {r.rationale}</div>)}
      {open && (
        role === "reviewer" ? (
          <div>
            <label htmlFor={"why-" + c.id}>Your rationale</label>
            <textarea id={"why-" + c.id} rows={2} value={why} onChange={(e) => setWhy(e.target.value)} maxLength={500} />
            {err && <div className="err" role="alert">{err}</div>}
            <div className="row" style={{ marginTop: 6 }}>
              <button className="btn small" disabled={why.trim().length < 5} onClick={() => decide("approve")}>Approve</button>
              <button className="btn alt small" disabled={why.trim().length < 5} onClick={() => decide("changes")}>Request changes</button>
              <button className="btn warn small" disabled={why.trim().length < 5} onClick={() => decide("reject")}>Reject</button>
            </div>
          </div>
        ) : <p className="small muted">Switch to <b>I am the reviewer</b> above to decide. You cannot approve your own suggestion.</p>
      )}
      {c.status === "approved" && <button className="link" onClick={() => nav.go("graph", c.substitution_id)}>See it in the graph</button>}
    </article>
  );
}
