import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { AlertTriangle, Anchor, Bell, Database, History, Layers3, Map as MapIcon, PanelLeftClose, PanelLeftOpen,
  Route, Search, Settings, Ship, Snowflake, Wifi, WifiOff } from "lucide-react";
import { api, IS_SNAPSHOT, SNAPSHOT, type Grid, type Place, type Status } from "../lib/api";
import { cn } from "../lib/cn";
import { ageLabel, fmtCoord, fmtUtc } from "../lib/format";
import { fromLonLat } from "ol/proj";
import { PROJ, lonLat } from "../lib/proj";
import { type Layers, type Section, useApp } from "../state";
import { Button } from "./ui/button";
import { Switch } from "./ui/switch";
import { Tag, Tip } from "./StatusExports";

const NAV: [Section, string, React.ElementType][] = [
  ["map", "Live map", MapIcon], ["route", "Route planner", Route], ["ice", "Ice detection", Snowflake],
  ["vessels", "Vessel tracking", Ship], ["alerts", "Alerts", Bell], ["history", "Historical data", History],
  ["settings", "Settings", Settings]];

export function TopBar({ status, online }: { status?: Status; online: boolean }) {
  const [now, setNow] = useState(new Date());
  useEffect(() => { const t = setInterval(() => setNow(new Date()), 30_000); return () => clearInterval(t); }, []);
  const worst = status?.products.some((p) => p.label === "Stale") ? "Stale"
    : status?.products.every((p) => p.label === "Unavailable") ? "Unavailable" : "Latest NSIDC data";
  const lastCheck = status?.products.map((p) => p.last_checked).filter(Boolean).sort().at(-1);
  return (
    <header className="flex h-11 shrink-0 items-center gap-4 border-b border-line bg-slate px-3">
      <div className="flex items-center gap-2">
        <Anchor className="size-4 text-mist" aria-hidden />
        <span className="text-[14px] font-semibold tracking-tight text-neutral">PolarNav</span>
        <Tip label="Working title: an ice-navigation platform named PolarNav already exists (Copernicus Data Space, 2026).">
          <span className="cursor-help text-[11px] text-mist underline decoration-dotted underline-offset-2">working title</span>
        </Tip>
      </div>
      <div className="h-5 w-px bg-line" />
      <span className="text-mist">Region <span className="text-neutral">Southern Ocean</span> · <span className="num">EPSG:3412</span></span>
      <div className="ml-auto flex items-center gap-3">
        {IS_SNAPSHOT && <Tip label={`Offline snapshot of real API responses taken ${fmtUtc(SNAPSHOT?.taken_at)}. Nothing updates.`}><span><Tag label="Snapshot" /></span></Tip>}
        <span className={cn("flex items-center gap-1.5", online ? "text-mist" : "text-caution")}>
          {online ? <Wifi className="size-3.5" aria-hidden /> : <WifiOff className="size-3.5" aria-hidden />}
          {IS_SNAPSHOT ? "No server (snapshot)" : online ? "API connected" : "API unreachable · showing cached data"}
        </span>
        {IS_SNAPSHOT ? <span className="text-mist">Status as of <span className="num text-neutral">{fmtUtc(SNAPSHOT?.taken_at)}</span></span> : <Tag label={worst} />}
        {!IS_SNAPSHOT && <span className="text-mist">Last NSIDC check <span className="num text-neutral">{ageLabel(lastCheck)}</span></span>}
        <span className="num text-neutral">{now.toISOString().slice(11, 16)} UTC</span>
      </div>
    </header>
  );
}

const LAYERS: [keyof Layers, string, string?][] = [
  ["seaice", "Sea-ice concentration"], ["edge", "Ice edge (15 %, derived)"], ["icebergs", "Iceberg observations", "Unavailable"],
  ["vessels", "Vessel positions", "Unavailable"], ["route", "Planned routes"], ["places", "Ports and stations"],
  ["graticule", "Graticule"]];

export function LeftPanel({ places }: { places: Place[] }) {
  const { s, set, layer } = useApp();
  const [q, setQ] = useState("");
  const [msg, setMsg] = useState<string | null>(null);
  const alerts = useQuery({ queryKey: ["alerts"], queryFn: api.alerts });
  const nAlerts = alerts.data?.filter((a) => a.level !== "informational").length ?? 0;

  function search(e: React.FormEvent) {
    e.preventDefault();
    const m = q.match(/^\s*(-?\d+(?:\.\d+)?)\s*[, ]\s*(-?\d+(?:\.\d+)?)\s*$/);
    if (m) {
      const lat = +m[1], lon = +m[2];
      if (lat > -30 || lat < -90) { setMsg("Latitude must be between -90 and -30 (Southern Ocean)."); return; }
      const xy = fromLonLat([lon, lat], PROJ).map(Math.round);
      set({ fitTo: xy, selected: xy, section: "map" });
      setMsg(null); return;
    }
    const p = places.find((x) => x.name.toLowerCase().includes(q.trim().toLowerCase()));
    if (p && q.trim()) { set({ fitTo: p.xy, selected: p.xy, section: "map" }); setMsg(null); }
    else setMsg("No match. Try a station or port name, or “-66.5, 80” (lat, lon).");
  }

  if (!s.leftOpen)
    return (
      <nav className="flex w-11 shrink-0 flex-col items-center gap-1 border-r border-line bg-slate py-2" aria-label="Primary">
        <Button variant="ghost" size="icon" onClick={() => set({ leftOpen: true })} aria-label="Expand panel"><PanelLeftOpen /></Button>
        {NAV.map(([k, label, Icon]) => (
          <Tip key={k} label={label}><Button variant="ghost" size="icon" aria-label={label} onClick={() => set({ section: k, rightOpen: true })}
            className={cn(s.section === k && "bg-steel text-neutral")}><Icon /></Button></Tip>))}
      </nav>
    );

  return (
    <aside className="scroll-thin flex w-60 shrink-0 flex-col overflow-y-auto border-r border-line bg-slate transition-[width] duration-200" aria-label="Navigation and layers">
      <form onSubmit={search} className="border-b border-line p-2.5">
        <label className="flex h-8 items-center gap-2 rounded-[var(--radius-sm)] border border-line bg-navy px-2 focus-within:border-mist">
          <Search className="size-3.5 text-mist" aria-hidden />
          <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search place or lat, lon"
            className="w-full bg-transparent text-[13px] text-neutral outline-none placeholder:text-mist/70" aria-label="Geographic search" />
        </label>
        {msg && <p className="mt-1.5 text-[11px] text-caution" role="status">{msg}</p>}
      </form>
      <nav className="border-b border-line p-1.5" aria-label="Primary">
        <ul>
          {NAV.map(([k, label, Icon]) => (
            <li key={k}>
              <button onClick={() => set({ section: k, rightOpen: true })} aria-current={s.section === k ? "page" : undefined}
                className={cn("flex h-8 w-full items-center gap-2.5 rounded-[var(--radius-sm)] px-2 text-left text-mist hover:bg-steel hover:text-neutral",
                  s.section === k && "bg-steel text-neutral")}>
                <Icon className="size-4" aria-hidden />{label}
                {k === "alerts" && nAlerts > 0 && <span className="num ml-auto rounded-[var(--radius-sm)] bg-caution/20 px-1.5 text-[11px] text-caution">{nAlerts}</span>}
                {k === "vessels" && <span className="ml-auto text-[11px] text-mist/70">n/a</span>}
              </button>
            </li>))}
        </ul>
      </nav>
      <section className="border-b border-line p-2.5" aria-labelledby="layers-h">
        <h2 id="layers-h" className="mb-1.5 flex items-center gap-1.5 text-[12px] font-semibold text-mist"><Layers3 className="size-3.5" aria-hidden />Layers</h2>
        <ul className="space-y-0.5">
          {LAYERS.map(([k, label, na]) => (
            <li key={k} className="flex h-7 items-center justify-between gap-2">
              <label htmlFor={`l-${k}`} className={cn("truncate", na ? "text-mist/60" : "text-neutral")}>{label}</label>
              {na ? <Tip label={k === "icebergs" ? "NSIDC publishes no current Antarctic iceberg observations." : "No verified vessel-position source is integrated."}>
                <span className="text-[11px] text-mist/70">Unavailable</span></Tip>
                : <Switch id={`l-${k}`} checked={s.layers[k]} onCheckedChange={(on) => layer(k, on)} />}
            </li>))}
        </ul>
      </section>
      <div className="mt-auto flex items-center justify-between p-2">
        <span className="flex items-center gap-1.5 text-[11px] text-mist"><Database className="size-3.5" aria-hidden />Ice data: NSIDC only</span>
        <Button variant="ghost" size="icon" onClick={() => set({ leftOpen: false })} aria-label="Collapse panel"><PanelLeftClose /></Button>
      </div>
    </aside>
  );
}

const BINS: [string, string][] = [["#3E5C70", "15–30"], ["#5F7F93", "30–50"], ["#8BA5B5", "50–70"], ["#B9CBD5", "70–90"], ["#E6EEF2", "90–100"]];

export function Legend({ grid }: { grid: Grid | null }) {
  const { s } = useApp();
  return (
    <div className="pointer-events-auto absolute bottom-9 right-2 w-56 rounded-[var(--radius-md)] border border-line bg-navy/92 p-2.5 text-[11px]" aria-label="Map legend">
      <div className="mb-1.5 flex items-center justify-between">
        <span className="font-semibold text-neutral">Sea-ice concentration (%)</span><Tag label="Observed" />
      </div>
      <div className="flex">
        {BINS.map(([c, l]) => <div key={l} className="flex-1"><div className="h-2.5" style={{ background: c }} /><div className="num mt-0.5 text-center text-mist">{l}</div></div>)}
      </div>
      <p className="mt-1 text-mist">Open water &lt; 15 % is transparent. {grid ? <>NSIDC {grid.dataset_id} v{grid.version}, {grid.temporal} {grid.temporal === "monthly" ? "mean" : "field"}.</> : "No grid loaded."}</p>
      <div className="mt-2 space-y-1 border-t border-line pt-2 text-mist">
        <div className="flex items-center gap-2"><svg width="22" height="6" aria-hidden><line x1="0" y1="3" x2="22" y2="3" stroke="#D5E0E5" strokeDasharray="4 3" strokeWidth="1.2" /></svg>Ice edge, 15 % contour <span className="ml-auto">Derived</span></div>
        {s.plan && <>
          <div className="flex items-center gap-2"><svg width="22" height="6" aria-hidden><line x1="0" y1="3" x2="22" y2="3" stroke="#D5E0E5" strokeWidth="2.5" /></svg>Selected route, ice of {s.plan.ice_data.observation_period}<span className="ml-auto">Preliminary</span></div>
          <div className="flex items-center gap-2"><svg width="22" height="6" aria-hidden><line x1="0" y1="3" x2="22" y2="3" stroke="#AAB7BE" strokeDasharray="7 5" strokeWidth="1.3" /></svg>Alternatives</div></>}
        <div className="flex items-center gap-2"><span className="h-2.5 w-[22px] border border-line bg-steel" aria-hidden />Land, ice shelf or no data (NSIDC mask)</div>
        <div className="flex items-center gap-2"><svg width="22" height="10" aria-hidden><circle cx="11" cy="5" r="3.5" fill="#101820" stroke="#AAB7BE" strokeWidth="1.5" /></svg>Port / station</div>
        <div className="flex items-center gap-2 text-mist/70"><span className="w-[22px] text-center">—</span>Icebergs: unavailable from NSIDC</div>
      </div>
    </div>
  );
}

export function BottomStrip({ status, grid, cursor }: { status?: Status; grid: Grid | null; cursor: [number, number] | null }) {
  const { s } = useApp();
  const ext = status?.products.find((p) => p.key === "G02135_V4_DAILY_EXTENT");
  return (
    <footer className="flex h-8 shrink-0 items-center gap-4 overflow-x-auto border-t border-line bg-slate px-3 text-[11px] text-mist" aria-label="Data freshness">
      {grid ? (
        <span className="flex shrink-0 items-center gap-1.5">
          <span className="text-neutral">Sea ice</span> NSIDC {grid.dataset_id} v{grid.version} · <span className="num text-neutral">{grid.period_label}</span>
          · observation date · published <span className="num">{fmtUtc(grid.published_at)}</span> · retrieved <span className="num">{fmtUtc(grid.retrieved_at)}</span>
        </span>) : <span>Sea ice: no grid ingested</span>}
      <span className="h-3 w-px shrink-0 bg-line" />
      <span className="shrink-0">Extent G02135 <span className="num text-neutral">{ext?.latest_obs ? fmtUtc(ext.latest_obs, false) : "—"}</span></span>
      <span className="h-3 w-px shrink-0 bg-line" />
      <span className="flex shrink-0 items-center gap-1"><AlertTriangle className="size-3" aria-hidden />Icebergs unavailable</span>
      <span className="h-3 w-px shrink-0 bg-line" />
      <span className="shrink-0">Live feeds: none</span>
      <span className="ml-auto shrink-0 num text-neutral">
        {s.pick === "measure" && s.measureNm != null ? `Measured ${s.measureNm.toFixed(1)} nm   ` : ""}
        {cursor ? fmtCoord(cursor[0], cursor[1]) : s.selected ? fmtCoord(...lonLat(s.selected)) : "—"}
      </span>
    </footer>
  );
}
