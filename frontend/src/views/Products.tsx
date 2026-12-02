import { useEffect, useState } from "react";
import { api, type ProductDetail } from "../api";
import type { Nav } from "../App";
import { QueryPanel } from "../components/bits";
import PriceChart from "../components/PriceChart";
import { eur, num } from "../ui";

export default function Products({ nav, initial }: { nav: Nav; initial?: string }) {
  const [q, setQ] = useState(initial ?? "");
  const [list, setList] = useState<{ barcode: string; name: string; brand?: string; quantity_text?: string }[] | null>(null);
  const [p, setP] = useState<ProductDetail | null>(null);
  const [err, setErr] = useState("");

  const open = async (code: string) => {
    setErr("");
    try { setP(await api.product(code)); } catch (e) { setP(null); setErr((e as Error).message.includes("not found") ? "That barcode is not in the graph. You can look it up in Open Food Facts from Discover." : (e as Error).message); }
  };
  const search = async (text: string) => {
    setErr(""); setP(null);
    if (/^\d{8,14}$/.test(text.trim())) { await open(text.trim()); setList(null); return; }
    const r = await api.products(text.trim());
    setList(r.products);
  };
  useEffect(() => { if (initial) { setQ(initial); search(initial); } /* eslint-disable-next-line react-hooks/exhaustive-deps */ }, [initial]);

  return (
    <div className="grid reading">
      <section className="card">
        <h2>Products</h2>
        <form className="searchbar" onSubmit={(e) => { e.preventDefault(); if (q.trim().length > 1) search(q); }}>
          <label htmlFor="prod-q" className="sr-only">Barcode or product name</label>
          <input id="prod-q" type="search" placeholder="Barcode or name, e.g. 3450970120302 or farine" value={q} onChange={(e) => setQ(e.target.value)} />
          <button className="btn">Search</button>
        </form>
        <p className="muted small">The graph holds 98 real products with French prices. A barcode that is not here can be looked up live in Open Food Facts from <button className="link" onClick={() => nav.go("discover", q)}>Discover</button>.</p>
      </section>
      {err && <div className="note" role="alert">{err} {/^\d{8,14}$/.test(q.trim()) && <button className="link" onClick={() => nav.go("discover", q.trim())}>Look it up</button>}</div>}
      {list && (list.length === 0 ? <div className="card">No product matches “{q}”.</div> : (
        <div className="grid cols">{list.map((x) => <button key={x.barcode} className="card" style={{ textAlign: "left" }} onClick={() => open(x.barcode)}><b>{x.name}</b><div className="muted small">{x.brand} · {x.quantity_text} · {x.barcode}</div></button>)}</div>
      ))}
      {p && <Detail p={p} nav={nav} open={open} />}
    </div>
  );
}

function Detail({ p, nav, open }: { p: ProductDetail; nav: Nav; open: (c: string) => void }) {
  const pr = p.product as Record<string, unknown>;
  return (
    <div className="grid">
      <section className="card">
        <h2>{p.product.name}</h2>
        <p className="muted small">{p.product.brand} · barcode {p.product.barcode} · {String(pr.quantity_text ?? "")}</p>
        {p.ingredient.id && <p className="small">Instance of ingredient <button className="link" onClick={() => nav.go("graph", p.ingredient.id!)}>{p.ingredient.name}</button></p>}
        {p.price ? (
          <p><b>{eur(p.price.price)}</b> <span className="muted small">{p.price.basis}; range {eur(p.price.min)}–{eur(p.price.max)}; newest {p.price.newest}{p.price.old ? " (old)" : ""}{p.price.stores.length ? `; ${p.price.stores.join(", ")}` : ""}</span></p>
        ) : <p><span className="tag warn">price unknown</span> No observation in France.</p>}
        {p.data_flags.map((f) => <div key={f} className="note">{f}</div>)}
        <div className="grid cols">
          <div className="metric"><span className="small muted">Energy / 100 g (label)</span><b>{num(pr.kcal_100 as number | null)} kcal</b></div>
          <div className="metric"><span className="small muted">Protein / carbs / fat</span><b>{num(pr.protein_100 as number | null, 1)} / {num(pr.carbs_100 as number | null, 1)} / {num(pr.fat_100 as number | null, 1)} g</b></div>
        </div>
        <p className="small muted">Nutrition is as declared in Open Food Facts (crowd-sourced) and may contain errors; it is not copied into the generic ingredient profile.</p>
      </section>
      <section className="card">
        <h3>Allergens, lactose and additives</h3>
        <div className="row">{p.allergens.declared.length ? p.allergens.declared.map((a) => <span key={a} className="tag warn">contains {a}</span>) : <span className="tag">{p.allergens.label_data_present ? "none declared" : "no label data"}</span>}
          {p.allergens.traces.map((a) => <span key={a} className="tag">may contain {a}</span>)}</div>
        <p className="small"><b>{p.allergens.warning}</b></p>
        <div className="row">
          {p.labels.lactose_free && <span className="tag ok">label: lactose-free</span>}
          {p.labels.colourings_free && <span className="tag ok">label: no colourings</span>}
          {p.allergens.declared.includes("milk") && !p.labels.lactose_free && <span className="tag warn">milk: may contain lactose</span>}
        </div>
        <h4 style={{ margin: "10px 0 4px" }}>Additives</h4>
        {p.additives.length ? <div className="row">{p.additives.map((a) => <span key={a.code} className={"tag " + (a.colour ? "warn" : "")}>{a.code} · {a.class}</span>)}</div> : <p className="small muted">None recorded.</p>}
        <p className="small muted">{p.additives_note}</p>
      </section>
      <section className="card">
        <h3>Origin</h3>
        {p.origins.length ? p.origins.map((o, i) => <p key={i} className="small"><b>{o.text}</b><br /><span className="muted">{o.origin_type} · {o.observed_at} · {o.precision}</span></p>) : <p><span className="tag warn">origin unknown</span> No origin is declared for this product.</p>}
        <p className="muted small">{p.origin_note} National production statistics are never used to infer where a product comes from.</p>
      </section>
      {p.alternatives.length > 0 && (
        <section className="card"><h3>Other products for the same ingredient</h3>
          <table className="t"><thead><tr><th>Product</th><th>Pack</th><th>Price</th><th>Per kg/L</th></tr></thead>
            <tbody>{p.alternatives.map((a) => <tr key={a.barcode}><td><button className="link" onClick={() => open(a.barcode)}>{a.name.slice(0, 40)}</button></td><td>{a.pack}</td><td>{eur(a.price)}</td><td>{a.price_per_unit == null ? "unknown" : eur(a.price_per_unit)}</td></tr>)}</tbody></table>
        </section>
      )}
      <section className="card"><h3>Price history</h3>
        <PriceChart obs={p.observations} unit={`${String(pr.package_quantity ?? "")} ${String(pr.package_unit ?? "")}`.trim()} />
      </section>
      {p.observations.length > 0 && (
        <section className="card"><h3>Price observations (table)</h3>
          <table className="t"><thead><tr><th>Date</th><th>Price</th><th>Store</th></tr></thead>
            <tbody>{p.observations.map((o, i) => <tr key={i}><td>{o.date}</td><td>{eur(o.amount)}{o.discounted ? " (discounted)" : ""}</td><td>{o.store || "not named"} {o.city}</td></tr>)}</tbody></table>
        </section>
      )}
      <QueryPanel queries={p.queries} />
    </div>
  );
}
