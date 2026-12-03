import { useCallback, useEffect, useState } from "react";
import { api, getToken, type Freshness } from "./api";
import { Toast } from "./components/bits";
import type { PantryItem } from "./components/Pantry";
import Community from "./views/Community";
import Discover from "./views/Discover";
import Explore from "./views/Explore";
import GraphExplorer from "./views/GraphExplorer";
import Home from "./views/Home";
import HowItWorks from "./views/HowItWorks";
import Products from "./views/Products";
import Recipe from "./views/Recipe";

export type View = "home" | "recipes" | "recipe" | "products" | "graph" | "community" | "discover" | "how";
export interface Nav { go: (v: View, param?: string) => void; toast: (t: string) => void; pantry: PantryItem[]; setPantry: (p: PantryItem[]) => void; role: string | null; refreshWho: () => void; avoid: string[]; setAvoid: (a: string[]) => void }

const TABS: { v: View; label: string }[] = [
  { v: "home", label: "Home" }, { v: "recipes", label: "Recipes" }, { v: "products", label: "Products" },
  { v: "graph", label: "How it connects" }, { v: "community", label: "Suggest a swap" }, { v: "discover", label: "Add a food" }, { v: "how", label: "How it works" },
];

function parseHash(): { view: View; param?: string } {
  const [, v, p] = window.location.hash.replace(/^#/, "").split("/");
  return { view: (TABS.some((t) => t.v === v) || v === "recipe" ? v : "home") as View, param: p ? decodeURIComponent(p) : undefined };
}

export default function App() {
  const [route, setRoute] = useState(parseHash());
  const [pantry, setPantry] = useState<PantryItem[]>([]);
  const [avoid, setAvoidState] = useState<string[]>(() => { try { return JSON.parse(localStorage.getItem("fg_avoid") ?? "[]"); } catch { return []; } });
  const setAvoid = useCallback((a: string[]) => { setAvoidState(a); localStorage.setItem("fg_avoid", JSON.stringify(a)); }, []);
  const [msg, setMsg] = useState("");
  const [ready, setReady] = useState(false);
  const [who, setWho] = useState<{ role: string | null; workspace: string | null }>({ role: null, workspace: null });
  const [fatal, setFatal] = useState("");

  const [fresh, setFresh] = useState<Freshness | null>(null);
  const refreshWho = useCallback(() => { api.stats().then((s) => { setWho({ role: s.role, workspace: s.workspace }); setFresh(s.freshness); }).catch(() => undefined); }, []);
  useEffect(() => {
    const onHash = () => setRoute(parseHash());
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);
  useEffect(() => {
    // Every visitor gets an isolated demo workspace automatically; no sign-up. If the stored token expired, ask for a new one.
    (async () => {
      try {
        if (getToken()) { try { await api.stats(); } catch { await api.session(); } } else { await api.session(); }
        refreshWho(); setReady(true);
      } catch (e) { setFatal(String((e as Error).message)); }
    })();
  }, [refreshWho]);

  const go = useCallback((v: View, param?: string) => { window.location.hash = `#/${v}${param ? "/" + encodeURIComponent(param) : ""}`; window.scrollTo(0, 0); }, []);
  const nav: Nav = { go, toast: setMsg, pantry, setPantry, role: who.role, refreshWho, avoid, setAvoid };

  if (fatal) return <main><div className="err" role="alert">Could not reach the FoodGraph API: {fatal}. Is it running?</div></main>;
  if (!ready) return <main><p>Starting your demo workspace…</p></main>;
  const current: View = route.view === "recipe" ? "recipes" : route.view;
  return (
    <>
      <header className="top">
        <div className="top-in">
          <button className="logo" onClick={() => go("home")} aria-label="FoodGraph home">Food<b>Graph</b></button>
          <nav className="nav" aria-label="Main">
            {TABS.map((t) => <button key={t.v} aria-current={current === t.v ? "page" : undefined} onClick={() => go(t.v)}>{t.label}</button>)}
          </nav>
          <span className="who" title="You get your own private copy of the data: what you add here is not shared and can be reset">{who.role === "reviewer" ? "Reviewing" : "Your own sandbox"}</span>
        </div>
      </header>
      <main>
        {route.view === "home" && <Home nav={nav} />}
        {route.view === "recipes" && <Explore nav={nav} />}
        {route.view === "recipe" && route.param && <Recipe id={route.param} nav={nav} />}
        {route.view === "products" && <Products nav={nav} initial={route.param} />}
        {route.view === "graph" && <GraphExplorer nav={nav} initial={route.param} />}
        {route.view === "community" && <Community nav={nav} />}
        {route.view === "how" && <HowItWorks nav={nav} />}
        {route.view === "discover" && <Discover nav={nav} initial={route.param} />}
      </main>
      <footer>
        <p><b>Not medical or allergy advice.</b> Numbers are estimates; what is unknown is shown as unknown. Always read the product label.</p>
        {fresh?.fetched && <DataFreshness f={fresh} />}
        <details><summary>Data and credits</summary>
          <p>Open Food Facts and Open Prices (ODbL, © contributors), CIQUAL 2025 (Anses, Licence Ouverte 2.0), Wikidata (CC0). Swap facts come from the university extension pages cited on each swap. Emoji are system glyphs.</p></details>
      </footer>
      {msg && <Toast text={msg} onDone={() => setMsg("")} />}
    </>
  );
}

const day = (iso: string) => new Date(iso + "T00:00:00Z").toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" });

// How fresh the data is, read from the graph (dataset sources and price observations), so it changes when the data is refreshed.
function DataFreshness({ f }: { f: Freshness }) {
  const p = f.prices;
  return (
    <p className="small fresh">
      <b>Data fetched {day(f.fetched!)}</b> ({f.datasets.map((d) => d.name.replace(/^Table de composition nutritionnelle des aliments /, "")).join(", ")}).
      {p.newest && <> Newest price observed {day(p.newest)}; {p.in_the_year_before_fetch} of {p.total} prices are from the year before the fetch, and every price shows its own date.</>}
    </p>
  );
}
