import { useEffect, useRef, useState } from "react";
import { api } from "../api";
import { emoji } from "../ui";

export interface PantryItem { id?: string; text?: string; name: string }

// Pantry editor: type to search the canonical ingredients (exact name/alias first, then full-text). Text the graph does not know is kept as a free entry.
export default function Pantry({ items, onChange, onDiscover, hideLabel = false }: { items: PantryItem[]; onChange: (i: PantryItem[]) => void; onDiscover: (q: string) => void; hideLabel?: boolean }) {
  const [text, setText] = useState("");
  const [sugg, setSugg] = useState<{ id: string; name: string; match: string }[]>([]);
  const [unknown, setUnknown] = useState(false);
  const timer = useRef<number | undefined>(undefined);
  useEffect(() => {
    window.clearTimeout(timer.current);
    if (text.trim().length < 2) { setSugg([]); setUnknown(false); return; }
    timer.current = window.setTimeout(() => {
      api.ingredients(text).then((r) => { setSugg(r.matches ?? []); setUnknown(!r.found); }).catch(() => setSugg([]));
    }, 180);
    return () => window.clearTimeout(timer.current);
  }, [text]);
  const add = (it: PantryItem) => {
    if (!items.some((x) => (x.id && x.id === it.id) || (!x.id && x.text === it.text))) onChange([...items, it]);
    setText(""); setSugg([]);
  };
  const onEnter = () => {
    if (!text.trim()) return;
    if (sugg[0]?.match === "exact") add({ id: sugg[0].id, name: sugg[0].name });
    else add({ text: text.trim(), name: text.trim() });
  };
  return (
    <div>
      <label htmlFor="pantry-input" className={hideLabel ? "sr-only" : undefined}>What is in your kitchen?</label>
      <div className="sugg">
        <input id="pantry-input" type="search" autoComplete="off" placeholder="flour, milk, bananas…" value={text}
          onChange={(e) => setText(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter") onEnter(); }} />
        {text.trim().length >= 2 && (sugg.length > 0 || unknown) && (
          <ul aria-label="Matching ingredients">
            {sugg.map((s) => (
              <li key={s.id}><button onClick={() => add({ id: s.id, name: s.name })}>{emoji(s.id)} {s.name} <span className="muted small">{s.match === "exact" ? "exact match" : s.match === "spelling" ? "close spelling: did you mean this?" : "similar"}</span></button></li>
            ))}
            {unknown && <li><button onClick={() => onDiscover(text.trim())}>🔎 “{text.trim()}” is not in the graph: discover it from sources</button></li>}
          </ul>
        )}
      </div>
      <div className="row" style={{ marginTop: 8 }} aria-label="Pantry">
        {items.map((it, i) => (
          <span className="chip" key={(it.id ?? it.text) + String(i)}>
            {it.id ? emoji(it.id) : "❓"} {it.name}
            <button aria-label={`Remove ${it.name}`} onClick={() => onChange(items.filter((_, j) => j !== i))}>×</button>
          </span>
        ))}
        {items.length === 0 && <span className="muted small">Add what you have, or load an example.</span>}
      </div>
    </div>
  );
}
