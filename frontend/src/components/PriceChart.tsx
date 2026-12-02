import { eur } from "../ui";

interface Obs { amount: number; date: string; store: string; city: string; discounted: boolean }

// Price history as an SVG line chart: one dot per real observation (dated, with its store). Gaps are gaps; nothing is interpolated or smoothed.
export default function PriceChart({ obs, unit }: { obs: Obs[]; unit: string }) {
  if (obs.length < 2) return <p className="muted small">{obs.length === 1 ? "Only one observation: no trend can be drawn." : "No price observations in France."}</p>;
  const W = 560, H = 220, L = 52, R = 14, T = 14, B = 34;
  const t = obs.map((o) => new Date(o.date).getTime());
  const t0 = Math.min(...t), t1 = Math.max(...t, t0 + 86400000);
  const lo = Math.min(...obs.map((o) => o.amount)), hi = Math.max(...obs.map((o) => o.amount));
  const pad = Math.max((hi - lo) * 0.15, 0.05), y0 = Math.max(0, lo - pad), y1 = hi + pad;
  const x = (ms: number) => L + ((ms - t0) / (t1 - t0)) * (W - L - R);
  const y = (v: number) => T + (1 - (v - y0) / (y1 - y0)) * (H - T - B);
  const pts = obs.map((o, i) => ({ ...o, cx: x(t[i]), cy: y(o.amount) }));
  const ticks = [y0 + pad * 0.5, (y0 + y1) / 2, y1 - pad * 0.5];
  const fmt = (ms: number) => new Date(ms).toISOString().slice(0, 10);
  const desc = `Price history from ${fmt(t0)} to ${fmt(t1)}: lowest ${eur(lo)}, highest ${eur(hi)}, ${obs.length} observations.`;
  return (
    <figure style={{ margin: 0 }}>
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={desc} style={{ width: "100%", height: "auto", background: "#fffdf8", border: "1px solid var(--line)", borderRadius: 12 }}>
        {ticks.map((v) => <g key={v}><line x1={L} x2={W - R} y1={y(v)} y2={y(v)} stroke="#eadfce" /><text x={L - 6} y={y(v) + 4} textAnchor="end" fontSize="11" fill="#5e5246">{eur(v)}</text></g>)}
        {pts.slice(1).map((q, i) => {   // a long gap is drawn dashed: no observation does not mean a stable price
          const a = pts[i], gap = (new Date(q.date).getTime() - new Date(a.date).getTime()) / 86400000 > 90;
          return <line key={i} x1={a.cx} y1={a.cy} x2={q.cx} y2={q.cy} stroke={gap ? "#8a7b68" : "#1f5c3f"} strokeWidth="2" strokeDasharray={gap ? "5 5" : undefined} />;
        })}
        {pts.map((p, i) => (
          <circle key={i} cx={p.cx} cy={p.cy} r={5} fill={p.discounted ? "#e07b00" : "#1f5c3f"} stroke="#fff" strokeWidth="1.5"><title>{`${p.date}: ${eur(p.amount)}${p.discounted ? " (discounted)" : ""} · ${p.store || "store not named"} ${p.city}`}</title></circle>
        ))}
        <text x={L} y={H - 10} fontSize="11" fill="#5e5246">{fmt(t0)}</text>
        <text x={W - R} y={H - 10} fontSize="11" fill="#5e5246" textAnchor="end">{fmt(t1)}</text>
      </svg>
      <figcaption className="small muted">Price per pack ({unit}) at each real observation; orange dots are discounted prices; dashed lines cross more than 90 days without any observation. Change from first to last: {eur(obs[obs.length - 1].amount - obs[0].amount)}. Observations come from different stores, so a change can be the store, not the market.</figcaption>
    </figure>
  );
}
