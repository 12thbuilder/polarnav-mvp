import { useEffect, useMemo, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, ChevronDown, CloudOff, Crosshair, MapPin, Pause, Play, Plus, RefreshCw, Ruler, Ship, SkipForward, Trash2, X } from "lucide-react";
import { api, ApiError, IS_SNAPSHOT, type Grid, type Place, type RouteAlt, type Status } from "../lib/api";
import { cn } from "../lib/cn";
import { fmtCoord, fmtNum, fmtUtc, hoursToDh } from "../lib/format";
import { lonLat } from "../lib/proj";
import { type Section, useApp } from "../state";
import { Button } from "./ui/button";
import { AlertRow, Field, SectionTitle, Tag } from "./StatusExports";

const errText = (e: unknown) => {
  if (e instanceof ApiError) {
    const d = (e.detail as any)?.detail;
    return typeof d === "string" ? d : d?.detail ?? `Request failed (HTTP ${e.status}).`;
  }
  return "Network error: the API could not be reached.";
};

function GridSummary({ grid }: { grid: Grid }) {
  return (
    <dl>
      <Field k="Classification" v={<Tag label="Observed" />} mono={false} />
      <Field k="Product" v={`NSIDC ${grid.dataset_id} v${grid.version} (${grid.temporal})`} mono={false} />
      <Field k="Observation period" v={grid.period_label} />
      <Field k="Published by NSIDC" v={fmtUtc(grid.published_at)} />
      <Field k="Retrieved" v={fmtUtc(grid.retrieved_at)} />
      <Field k="Extent (≥15 %)" v={`${fmtNum(grid.extent_mkm2, 2)} M km²`} />
      <Field k="Ice area" v={`${fmtNum(grid.area_mkm2, 2)} M km²`} />
      <Field k="Source file" v={<span className="break-all text-[11px]">{grid.file}</span>} />
    </dl>
  );
}

// ------------------------------------------------------------------ Live map: selection details + weather
export function MapDetails({ grid }: { grid: Grid | null }) {
  const { s, set } = useApp();
  const ll = s.selected ? lonLat(s.selected) : null;
  const val = useQuery({ queryKey: ["val", grid?.id, s.selected], enabled: !!grid && !!s.selected && !IS_SNAPSHOT,
    queryFn: () => api.value(grid!.id, s.selected![0], s.selected![1]) });
  const wx = useQuery({ queryKey: ["wx", ll?.map((v) => v.toFixed(1)).join()], enabled: !!ll, retry: false,
    queryFn: () => api.weather(ll![1], ll![0]) });
  return (
    <div className="space-y-5">
      <section>
        <SectionTitle aside={s.selected && <Button variant="ghost" size="sm" onClick={() => set({ selected: null })}><X />Clear</Button>}>Selected position</SectionTitle>
        {!ll ? <p className="text-mist">Click the map to inspect a position: ice concentration in that 25 km cell and the weather there.</p> : (
          <dl>
            <Field k="Position" v={fmtCoord(ll[0], ll[1])} />
            <Field k="Decimal" v={`${ll[1].toFixed(3)}, ${ll[0].toFixed(3)}`} />
            <Field k="Ice concentration" v={IS_SNAPSHOT ? "needs live API" : val.isLoading ? "…" : val.data?.inside_grid
              ? (val.data.concentration_pct == null ? "land / no data" : `${fmtNum(val.data.concentration_pct, 0)} %`) : "outside NSIDC grid"} />
            <Field k="From grid" v={grid ? `${grid.dataset_id} · ${grid.period_label}` : "—"} />
          </dl>)}
      </section>
      {ll && (
        <section>
          <SectionTitle aside={wx.data && <Tag label={wx.data.cache?.hit ? "Cached" : "Provider"} />}>Weather here</SectionTitle>
          {wx.isLoading ? <p className="text-mist">Requesting WeatherAPI.com…</p> : wx.error ? (
            <div className="flex gap-2 rounded-[var(--radius-md)] border border-line p-2.5 text-mist">
              <CloudOff className="mt-0.5 size-4 shrink-0" aria-hidden />
              <div><p className="font-medium text-neutral">{(wx.error as ApiError).status === 503 ? "Weather provider not configured" : "Weather unavailable"}</p>
                <p className="text-[12px]">{errText(wx.error)}</p></div>
            </div>) : wx.data && (
            <dl>
              <p className="mb-1 text-[11px] text-mist">{wx.data.current.classification}, valid {fmtUtc(wx.data.current.valid_at)}</p>
              <Field k="Wind" v={`${fmtNum(wx.data.current.wind_kn, 0)} kn from ${wx.data.current.wind_dir_deg ?? "—"}° (gust ${fmtNum(wx.data.current.gust_kn, 0)} kn)`} />
              <Field k="Visibility" v={`${fmtNum(wx.data.current.visibility_km, 0)} km`} />
              <Field k="Air temperature" v={`${fmtNum(wx.data.current.temp_c, 1)} °C`} />
              <Field k="Precipitation" v={`${fmtNum(wx.data.current.precip_mm, 1)} mm`} />
              <Field k="Max wind next 72 h (forecast)" v={`${fmtNum(Math.max(...wx.data.forecast.map((h: any) => h.wind_kn ?? 0)), 0)} kn`} />
              <p className="mt-1.5 text-[11px] text-mist">Atmospheric data only: no waves, swell, currents or sea ice.</p>
            </dl>)}
        </section>)}
      {grid && <section><SectionTitle>Displayed ice layer</SectionTitle><GridSummary grid={grid} /></section>}
      <section>
        <SectionTitle>Tools</SectionTitle>
        <div className="flex flex-wrap gap-2">
          <Button variant={s.pick === "measure" ? "default" : "outline"} size="sm" onClick={() => set({ pick: s.pick === "measure" ? "point" : "measure", measureNm: null })}>
            <Ruler />{s.pick === "measure" ? "Stop measuring" : "Measure distance"}</Button>
          <Button variant="outline" size="sm" onClick={() => set({ fitTo: [-4_000_000, -3_000_000, 4_000_000, 6_500_000] })}><Crosshair />Reset view</Button>
        </div>
        {s.pick === "measure" && <p className="mt-2 text-[12px] text-mist">Click points on the map; double-click to finish. Geodesic length: <span className="num text-neutral">{s.measureNm != null ? `${s.measureNm.toFixed(1)} nm` : "—"}</span></p>}
      </section>
    </div>
  );
}

// ------------------------------------------------------------------ Route planner
const CLASSES = ["PC1", "PC2", "PC3", "PC4", "PC5", "PC6", "PC7", "IA Super", "IA", "IB", "IC", "No ice class"];
const ICE = [["thin_fy_1", "Thin first-year 30–50 cm"], ["thin_fy_2", "Thin first-year 50–70 cm"], ["medium_fy_lt1m", "Medium first-year 70–100 cm"],
  ["medium_fy", "Medium first-year 100–120 cm"], ["thick_fy", "Thick first-year > 120 cm"], ["second_year", "Second-year"]];
const sel = "h-8 w-full rounded-[var(--radius-sm)] border border-line bg-navy px-2 text-[13px] text-neutral outline-none focus:border-mist";

export function RoutePlanner({ grid, places }: { grid: Grid | null; places: Place[] }) {
  const { s, set } = useApp();
  const [open, setOpen] = useState(false);
  const xyOf = (id: string, custom: number[] | null) => id === "custom" ? custom : places.find((p) => p.id === id)?.xy ?? null;
  const toLL = (xy: number[]) => { const [lon, lat] = lonLat(xy); return { lon, lat }; };
  const plan = useMutation({
    mutationFn: () => {
      const o = xyOf(s.originId, s.origin), d = xyOf(s.destId, s.destination);
      if (!o || !d) throw new Error("Choose an origin and a destination.");
      return api.plan({ origin: toLL(o), destination: toLL(d), via: s.via.map(toLL), grid_id: grid?.id, ship: s.ship },
        `${s.originId}->${s.destId}`);
    },
    onSuccess: (p) => {
      set({ plan: p, altKey: p.alternatives.find((a) => a.recommended)?.key ?? null, confirmedKey: null });
      const xs = p.alternatives.flatMap((a) => a.geometry?.coordinates ?? []);
      if (xs.length) set({ fitTo: [Math.min(...xs.map((c) => c[0])), Math.min(...xs.map((c) => c[1])), Math.max(...xs.map((c) => c[0])), Math.max(...xs.map((c) => c[1]))] });
    },
  });
  const choose = (k: string, xyKey: "origin" | "destination") => (e: React.ChangeEvent<HTMLSelectElement>) =>
    e.target.value === "pick" ? set({ pick: xyKey }) : set({ [k]: e.target.value } as any);
  const alts = s.plan?.alternatives ?? [];
  const rec = alts.find((a) => a.recommended);
  const cur = alts.find((a) => a.key === s.altKey) ?? rec;

  return (
    <div className="space-y-5">
      <section>
        <SectionTitle aside={<Tag label="Preliminary" />}>Voyage</SectionTitle>
        <div className="grid grid-cols-2 gap-2">
          <label className="col-span-2 text-[12px] text-mist">Origin
            <select className={sel} value={s.originId} onChange={choose("originId", "origin")}>
              {places.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
              {s.origin && <option value="custom">Map point {fmtCoord(...lonLat(s.origin))}</option>}
              <option value="pick">Pick on map…</option></select></label>
          <label className="col-span-2 text-[12px] text-mist">Destination
            <select className={sel} value={s.destId} onChange={choose("destId", "destination")}>
              {places.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
              {s.destination && <option value="custom">Map point {fmtCoord(...lonLat(s.destination))}</option>}
              <option value="pick">Pick on map…</option></select></label>
          {(s.pick === "origin" || s.pick === "destination" || s.pick === "via") &&
            <p className="col-span-2 flex items-center gap-1.5 text-[12px] text-caution" role="status"><MapPin className="size-3.5" />Click the map to set the {s.pick}.</p>}
          <div className="col-span-2 flex flex-wrap items-center gap-1.5">
            {s.via.map((v, i) => <span key={i} className="num inline-flex items-center gap-1 rounded-[var(--radius-sm)] border border-line px-1.5 py-0.5 text-[11px]">Via {i + 1} {fmtCoord(...lonLat(v))}
              <button aria-label={`Remove via ${i + 1}`} onClick={() => set({ via: s.via.filter((_, j) => j !== i) })}><X className="size-3" /></button></span>)}
            <Button variant="ghost" size="sm" onClick={() => set({ pick: "via" })} disabled={s.via.length >= 5}><Plus />Add via point</Button>
          </div>
          <label className="text-[12px] text-mist">Ice class
            <select className={sel} value={s.ship.ice_class} onChange={(e) => set({ ship: { ...s.ship, ice_class: e.target.value } })}>
              {CLASSES.map((c) => <option key={c}>{c}</option>)}</select></label>
          <label className="text-[12px] text-mist">Open-water speed (kn)
            <input type="number" min={4} max={25} step={0.5} className={sel + " num"} value={s.ship.speed_kn}
              onChange={(e) => set({ ship: { ...s.ship, speed_kn: Math.min(25, Math.max(4, +e.target.value || 13)) } })} /></label>
          <label className="text-[12px] text-mist">Installed power (kW)
            <input type="number" min={500} max={60000} step={500} className={sel + " num"} value={s.ship.power_kw}
              onChange={(e) => set({ ship: { ...s.ship, power_kw: Math.max(500, +e.target.value || 9000) } })} /></label>
          <label className="text-[12px] text-mist">Assumed ice type
            <select className={sel} value={s.ship.ice_type} onChange={(e) => set({ ship: { ...s.ship, ice_type: e.target.value } })}>
              {ICE.map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></label>
        </div>
        <p className="mt-2 text-[12px] text-mist">Ice: {grid ? <>NSIDC {grid.dataset_id} · <span className="num">{grid.period_label}</span> (the layer on the map)</> : "no grid"}</p>
        <Button className="mt-2 w-full" onClick={() => plan.mutate()} disabled={plan.isPending || !grid}>
          {plan.isPending ? <><RefreshCw className="animate-spin" />Computing alternatives…</> : <><Ship />Plan and compare routes</>}</Button>
        {plan.error && <p className="mt-2 text-[12px] text-critical" role="alert">{plan.error instanceof Error && !(plan.error instanceof ApiError) ? plan.error.message : errText(plan.error)}</p>}
        {IS_SNAPSHOT && <p className="mt-2 text-[11px] text-caution">Offline snapshot: only Cape Town → Bharati and Cape Town → Maitri with the default ship were precomputed.</p>}
      </section>

      {s.plan && cur && (
        <>
          <section>
            <SectionTitle>Alternatives</SectionTitle>
            <table className="w-full text-[12px]">
              <thead><tr className="text-left text-mist"><th className="pb-1 font-medium">Route</th><th className="pb-1 text-right font-medium">nm</th>
                <th className="pb-1 text-right font-medium">Time</th><th className="pb-1 text-right font-medium">In ice</th></tr></thead>
              <tbody>{alts.map((a: RouteAlt) => (
                <tr key={a.key} onClick={() => a.feasible && set({ altKey: a.key })} aria-selected={a.key === cur.key}
                  className={cn("cursor-pointer border-t border-line hover:bg-steel/60", a.key === cur.key && "bg-steel")}>
                  <td className="py-1.5 pr-1">{a.label}{a.recommended && <span className="ml-1 text-[11px] text-safe">· recommended</span>}
                    {s.confirmedKey === a.key && <span className="ml-1 text-[11px] text-neutral">· confirmed</span>}</td>
                  {a.feasible ? <><td className="num whitespace-nowrap pl-2 text-right">{fmtNum(a.distance_nm)}</td><td className="num whitespace-nowrap pl-2 text-right">{hoursToDh(a.time_h!)}</td>
                    <td className="num whitespace-nowrap pl-2 text-right">{fmtNum(a.ice_nm)} nm</td></> : <td colSpan={3} className="text-right text-mist">not feasible</td>}
                </tr>))}</tbody>
            </table>
          </section>
          <section>
            <SectionTitle aside={cur.recommended ? <span className="text-[11px] text-safe">Recommended</span> : null}>{cur.label}</SectionTitle>
            {cur.why && <p className="mb-2 text-neutral">{cur.why.join(" ")}</p>}
            <dl>
              <Field k="Distance" v={`${fmtNum(cur.distance_nm, 0)} nm`} />
              <Field k="Estimated time" v={`${hoursToDh(cur.time_h!)} at ${s.plan.ship.open_water_speed_kn as number} kn open water`} />
              <Field k="Fuel (estimate)" v={`${fmtNum(cur.fuel_t, 0)} t`} />
              <Field k="Ice exposure (≥15 %)" v={`${fmtNum(cur.ice_nm, 0)} nm, max ${cur.max_conc_pct} %`} />
              <Field k="Beyond POLARIS limit" v={`${fmtNum(cur.nogo_nm, 0)} nm`} />
              <Field k="Endpoint offsets" v={`${s.plan.endpoint_offsets_km.join(" / ")} km`} />
            </dl>
            <div className="mt-2 space-y-1.5">
              {(cur.hazards ?? []).map((h, i) => <AlertRow key={i} a={{ level: h.level as any, what: h.text, where: "Along this route", time: null, next_step: "Review this leg with current ice charts before committing." }} />)}
              <div className="rounded-[var(--radius-md)] border border-line p-2 text-[12px] text-mist">
                <p><span className="text-neutral">Icebergs:</span> {s.plan.icebergs.detail}</p>
                <p className="mt-1"><span className="text-neutral">Weather exposure:</span> {cur.weather ? (cur.weather.status === "ok"
                  ? `max wind now ${(cur.weather as any).max_wind_kn_now ?? "—"} kn, forecast 72 h ${(cur.weather as any).max_wind_kn_forecast_72h ?? "—"} kn, min visibility ${(cur.weather as any).min_visibility_km_now ?? "—"} km (${(cur.weather as any).points} sampled points)`
                  : (cur.weather as any).detail) : "evaluated for the recommended route only."}</p>
              </div>
            </div>
            <div className="mt-3 flex gap-2">
              <Button size="sm" variant={s.confirmedKey === cur.key ? "subtle" : "default"} onClick={() => set({ confirmedKey: cur.key })}><Check />{s.confirmedKey === cur.key ? "Confirmed for planning" : "Confirm this route"}</Button>
              <Button size="sm" variant="ghost" onClick={() => set({ plan: null, altKey: null, confirmedKey: null, via: [] })}><Trash2 />Clear</Button>
            </div>
            <p className="mt-2 text-[11px] text-caution">{s.plan.classification}. Confirming records your choice; it does not validate the route.</p>
          </section>
          <section>
            <button onClick={() => setOpen(!open)} className="flex w-full items-center justify-between text-[12px] font-semibold text-mist" aria-expanded={open}>
              Data timestamps and assumptions<ChevronDown className={cn("size-4 transition-transform", open && "rotate-180")} /></button>
            {open && (
              <div className="mt-2 space-y-2 text-[12px]">
                <dl>
                  <Field k="Ice grid" v={`${s.plan.ice_data.dataset_id} v${s.plan.ice_data.version}, ${s.plan.ice_data.observation_period}`} />
                  <Field k="Published" v={fmtUtc(s.plan.ice_data.published_at)} />
                  <Field k="Retrieved" v={fmtUtc(s.plan.ice_data.retrieved_at)} />
                  <Field k="Computed" v={fmtUtc(s.plan.computed_at)} />
                </dl>
                <ul className="list-disc space-y-1 pl-4 text-mist">{s.plan.assumptions.map((a) => <li key={a}>{a}</li>)}</ul>
              </div>)}
          </section>
        </>)}
    </div>
  );
}

// ------------------------------------------------------------------ Ice detection
export function IceDetection({ status, grid, grids }: { status?: Status; grid: Grid | null; grids: Grid[] }) {
  const daily = grids.filter((g) => g.temporal === "daily" && g.preferred).slice(-10).reverse();
  return (
    <div className="space-y-5">
      <section>
        <SectionTitle aside={<Tag label="Unavailable" />}>Iceberg observations</SectionTitle>
        <p className="text-neutral">No iceberg detections can be shown.</p>
        <p className="mt-1 text-[12px] text-mist">{status?.icebergs.reason}</p>
        <p className="mt-1 text-[12px] text-mist">NSIDC products checked: <span className="num">{status?.icebergs.checked.join(", ")}</span>. Sea-ice concentration is not iceberg detection and is never shown as such.</p>
      </section>
      {grid && <section><SectionTitle>Sea-ice concentration (on map)</SectionTitle><GridSummary grid={grid} /></section>}
      <section>
        <SectionTitle aside={<Tag label="Derived" />}>Ice edge</SectionTitle>
        <p className="text-[12px] text-mist">The dashed line is the 15 % concentration contour computed from the displayed NSIDC grid. It is an estimate of the pack-ice boundary, not an observed ice-edge product.</p>
      </section>
      <section>
        <SectionTitle>Recent daily fields (G10016 v4, NRT)</SectionTitle>
        <table className="w-full text-[12px]"><thead><tr className="text-left text-mist"><th className="font-medium">Date</th><th className="text-right font-medium">Extent M km²</th><th className="text-right font-medium">Published</th></tr></thead>
          <tbody>{daily.map((g) => <tr key={g.id} className="border-t border-line"><td className="num py-1">{g.obs_date}</td><td className="num text-right">{fmtNum(g.extent_mkm2, 2)}</td><td className="num text-right text-mist">{fmtUtc(g.published_at).slice(0, 12)}</td></tr>)}</tbody></table>
      </section>
    </div>
  );
}

export function Vessels() {
  return (
    <section>
      <SectionTitle aside={<Tag label="Unavailable" />}>Vessel tracking</SectionTitle>
      <p className="text-neutral">No vessel positions are shown.</p>
      <p className="mt-1 text-[12px] text-mist">No verified vessel-position (AIS) source is integrated. When one is connected, positions will appear with their own source and timestamp, and a lost connection will be shown here.</p>
    </section>
  );
}

export function Alerts() {
  const { s } = useApp();
  const q = useQuery({ queryKey: ["alerts"], queryFn: api.alerts });
  const route = (s.plan?.alternatives.find((a) => a.key === (s.altKey ?? "")) ?? s.plan?.alternatives.find((a) => a.recommended))?.hazards ?? [];
  return (
    <div className="space-y-5">
      {route.length > 0 && <section><SectionTitle>Route hazards</SectionTitle><ul>{route.map((h, i) => <AlertRow key={i} a={{ level: h.level as any, what: h.text, where: "Selected route", time: s.plan!.computed_at, next_step: "Review this leg with current ice charts." }} />)}</ul></section>}
      <section>
        <SectionTitle>Data and system</SectionTitle>
        {q.isLoading ? <p className="text-mist">Loading…</p> : q.error ? <p className="text-critical">{errText(q.error)}</p> :
          <ul>{q.data!.map((a, i) => <AlertRow key={i} a={a} />)}</ul>}
      </section>
    </div>
  );
}

// ------------------------------------------------------------------ Historical data
function ExtentChart({ year, mark }: { year: number; mark: string | null }) {
  const q = useQuery({ queryKey: ["extent"], queryFn: api.extent, staleTime: Infinity });
  const ref = useRef<HTMLDivElement>(null);
  const [w, setW] = useState(320);
  useEffect(() => { const ro = new ResizeObserver(([e]) => setW(e.contentRect.width)); if (ref.current) ro.observe(ref.current); return () => ro.disconnect(); }, []);
  const series = useMemo(() => {
    const by: Record<number, [number, number][]> = {};
    for (const p of q.data ?? []) {
      if (p.extent_mkm2 == null) continue;
      const d = new Date(p.date + "T00:00:00Z"); const y = d.getUTCFullYear();
      const doy = (Date.UTC(y, d.getUTCMonth(), d.getUTCDate()) - Date.UTC(y, 0, 1)) / 864e5;
      (by[y] ??= []).push([doy, p.extent_mkm2]);
    }
    return by;
  }, [q.data]);
  const H = 170, P = { l: 26, r: 6, t: 8, b: 18 };
  const x = (d: number) => P.l + (d / 365) * (w - P.l - P.r), y = (v: number) => P.t + (1 - v / 21) * (H - P.t - P.b);
  const years = Object.keys(series).map(Number).sort();
  let mx: number | null = null;
  if (mark) { const d = new Date(mark + "T00:00:00Z"); if (d.getUTCFullYear() === year) mx = x((+d - Date.UTC(year, 0, 1)) / 864e5); }
  return (
    <div ref={ref} className="w-full">
      {q.isLoading ? <p className="text-mist">Loading extent series…</p> : !years.length ? <p className="text-mist">No extent data ingested.</p> : (
        <svg width={w} height={H} role="img" aria-label={`Daily Antarctic sea-ice extent by year, ${years[0]} to ${years.at(-1)}, ${year} highlighted`}>
          {[0, 5, 10, 15, 20].map((v) => <g key={v}><line x1={P.l} x2={w - P.r} y1={y(v)} y2={y(v)} stroke="#263640" /><text x={P.l - 4} y={y(v) + 3} textAnchor="end" fontSize="10" fill="#AAB7BE" fontFamily="IBM Plex Mono">{v}</text></g>)}
          {["J", "F", "M", "A", "M", "J", "J", "A", "S", "O", "N", "D"].map((m, i) => <text key={i} x={x(i * 30.4 + 15)} y={H - 4} fontSize="10" textAnchor="middle" fill="#AAB7BE">{m}</text>)}
          {years.filter((yy) => yy !== year).map((yy) => <polyline key={yy} fill="none" stroke="#4A5E6A" strokeWidth="1" points={series[yy].map(([d, v]) => `${x(d)},${y(v)}`).join(" ")} />)}
          {series[year] && <polyline fill="none" stroke="#D5E0E5" strokeWidth="1.8" points={series[year].map(([d, v]) => `${x(d)},${y(v)}`).join(" ")} />}
          {mx != null && <line x1={mx} x2={mx} y1={P.t} y2={H - P.b} stroke="#D6A64A" strokeDasharray="3 3" />}
        </svg>)}
      <p className="mt-1 text-[11px] text-mist">Daily extent, M km² (NSIDC G02135 v4). Light line: {year}; grey: other years 2021–2026.</p>
    </div>
  );
}

export function HistoryPanel({ grids, grid, status }: { grids: Grid[]; grid: Grid | null; status?: Status }) {
  const { s, set } = useApp();
  const list = grids.filter((g) => g.preferred && g.temporal === s.temporal);
  const idx = Math.max(0, list.findIndex((g) => g.id === grid?.id));
  const [playing, setPlaying] = useState(false);
  useEffect(() => {
    if (!playing) return;
    const t = setInterval(() => {
      const next = list[idx + 1];
      if (!next) { setPlaying(false); return; }
      set({ gridId: next.id });
    }, 900);
    return () => clearInterval(t);
  }, [playing, idx, list, set]);
  const years = [...new Set(list.map((g) => +g.obs_date.slice(0, 4)))];
  const year = grid ? +grid.obs_date.slice(0, 4) : years.at(-1) ?? 2026;
  return (
    <div className="space-y-5">
      <section>
        <SectionTitle>Ice layer time</SectionTitle>
        <div className="mb-2 flex rounded-[var(--radius-sm)] border border-line p-0.5" role="radiogroup" aria-label="Temporal resolution">
          {(["monthly", "daily"] as const).map((t) => (
            <button key={t} role="radio" aria-checked={s.temporal === t} onClick={() => { setPlaying(false); set({ temporal: t, gridId: null }); }}
              className={cn("h-7 flex-1 rounded-[3px] text-[12px] text-mist", s.temporal === t && "bg-steel text-neutral")}>
              {t === "monthly" ? "Monthly means (G02202 v6)" : "Daily NRT (G10016 v4)"}</button>))}
        </div>
        {s.temporal === "monthly" && <div className="mb-2 flex flex-wrap gap-1">{years.map((y) => (
          <button key={y} onClick={() => { const g = list.filter((x) => +x.obs_date.slice(0, 4) === y).at(-1); if (g) set({ gridId: g.id }); }}
            className={cn("num h-7 rounded-[var(--radius-sm)] border border-line px-2 text-[12px] text-mist hover:bg-steel", y === year && "border-mist text-neutral")}>{y}</button>))}</div>}
        <input type="range" min={0} max={Math.max(0, list.length - 1)} value={idx} aria-label="Observation date"
          onChange={(e) => { setPlaying(false); set({ gridId: list[+e.target.value]?.id ?? null }); }} className="w-full accent-[#AAB7BE]" />
        <div className="mt-1 flex items-center justify-between">
          <span className="num text-neutral">{grid?.period_label ?? "—"}</span>
          <div className="flex gap-1">
            <Button size="icon" variant="outline" aria-label={playing ? "Pause playback" : "Play from here"} onClick={() => setPlaying(!playing)} disabled={idx >= list.length - 1 && !playing}>{playing ? <Pause /> : <Play />}</Button>
            <Button size="icon" variant="outline" aria-label="Jump to latest" onClick={() => { setPlaying(false); set({ gridId: list.at(-1)?.id ?? null }); }}><SkipForward /></Button>
          </div>
        </div>
        <p className="mt-1 text-[11px] text-mist">{grid && list.at(-1)?.id !== grid.id ? <Tag label="Historical" className="mr-1" /> : null}{list.length} {s.temporal} fields available{list.length ? `, ${list[0].period_label} – ${list.at(-1)!.period_label}` : ""}.</p>
      </section>
      <section><SectionTitle>Antarctic sea-ice extent 2021–2026</SectionTitle><ExtentChart year={year} mark={grid?.obs_date ?? null} /></section>
      {status && <section>
        <SectionTitle>Coverage of the requested window</SectionTitle>
        <dl>
          <Field k="Window" v={`Jan 2021 – latest 2026`} />
          <Field k="Available through" v={status.window.available_through ? fmtUtc(status.window.available_through, false).slice(3) : "—"} />
          <Field k="Monthly fields" v={`${status.monthly_coverage.covered} of ${status.monthly_coverage.months_in_window}`} />
          <Field k="Missing months" v={status.monthly_coverage.missing.length ? status.monthly_coverage.missing.join(", ") : "none"} />
        </dl>
      </section>}
    </div>
  );
}

// ------------------------------------------------------------------ Settings / data sources
export function SettingsPanel({ status }: { status?: Status }) {
  const qc = useQueryClient();
  const runs = useQuery({ queryKey: ["runs"], queryFn: api.runs, refetchInterval: IS_SNAPSHOT ? false : 15_000 });
  const sync = useMutation({ mutationFn: api.sync, onSuccess: () => setTimeout(() => qc.invalidateQueries(), 4000) });
  return (
    <div className="space-y-5">
      <section>
        <SectionTitle>Units and display</SectionTitle>
        <dl>
          <Field k="Distance / speed" v="nm / kn" /><Field k="Time" v="UTC" /><Field k="Projection" v="EPSG:3412 (NSIDC south)" />
          <Field k="Concentration" v="% of cell area" />
        </dl>
        <p className="mt-1 text-[11px] text-mist">The map uses the NSIDC grid's own polar stereographic projection, so 25 km cells are not resampled.</p>
      </section>
      <section>
        <SectionTitle aside={<Button size="sm" variant="outline" disabled={sync.isPending || IS_SNAPSHOT} onClick={() => sync.mutate()}><RefreshCw className={cn(sync.isPending && "animate-spin")} />Check NSIDC now</Button>}>Data sources</SectionTitle>
        {sync.error && <p className="mb-2 text-[12px] text-critical">{errText(sync.error)}</p>}
        {sync.isSuccess && <p className="mb-2 text-[12px] text-mist">Sync started. Results appear in the run history.</p>}
        <ul className="space-y-3">{status?.products.map((p) => (
          <li key={p.key} className="border-b border-line pb-3 last:border-0">
            <div className="flex items-start justify-between gap-2"><p className="font-medium text-neutral">NSIDC {p.dataset_id} v{p.version} <span className="font-normal text-mist">{p.temporal}</span></p><Tag label={p.label} /></div>
            <p className="text-[12px] text-mist">{p.title}</p>
            <dl className="mt-1 text-[12px]">
              <Field k="Observations" v={`${p.observations} (${p.first_obs ?? "—"} → ${p.latest_obs ?? "—"})`} />
              <Field k="Last checked" v={`${fmtUtc(p.last_checked)} · ${p.last_check_status}`} />
              <Field k="Last successful ingestion" v={fmtUtc(p.last_successful_ingestion)} />
            </dl>
            {p.last_check_status === "failed" && p.last_check_message && <p className="mt-1 break-all text-[11px] text-caution">{p.last_check_message.slice(0, 220)}</p>}
          </li>))}
          <li><div className="flex items-start justify-between"><p className="font-medium text-neutral">Iceberg observations</p><Tag label="Unavailable" /></div>
            <p className="text-[12px] text-mist">Not published by NSIDC for current Antarctic waters.</p></li>
          <li><div className="flex items-start justify-between"><p className="font-medium text-neutral">WeatherAPI.com</p><span className="text-[11px] text-mist">server-side key</span></div>
            <p className="text-[12px] text-mist">Atmospheric conditions only. Set POLARNAV_WEATHERAPI_KEY on the server to enable.</p></li>
        </ul>
        <p className="mt-2 text-[11px] text-mist">Daily check scheduled: {status?.next_scheduled_check ? fmtUtc(status.next_scheduled_check) : "scheduler off (run `python -m polarnav sync` or enable POLARNAV_ENABLE_SCHEDULER)"}. A daily check does not mean NSIDC publishes daily.</p>
      </section>
      <section>
        <SectionTitle>Ingestion history</SectionTitle>
        <table className="w-full text-[11px]"><thead><tr className="text-left text-mist"><th className="font-medium">Finished</th><th className="font-medium">Product</th><th className="font-medium">Result</th><th className="text-right font-medium">New</th></tr></thead>
          <tbody>{runs.data?.slice(0, 12).map((r) => <tr key={r.id} className="border-t border-line"><td className="num py-1">{fmtUtc(r.finished_at).slice(0, 18)}</td><td>{r.product.replace("_V", " v").replace(/_/g, " ").toLowerCase()}</td>
            <td className={cn(r.status === "failed" && "text-caution")}>{r.status}{r.trigger === "local" ? " (local file)" : ""}</td><td className="num text-right">{r.files_new + r.files_updated}</td></tr>)}</tbody></table>
      </section>
    </div>
  );
}

export const TITLES: Record<Section, string> = { map: "Live map", route: "Route planner", ice: "Ice detection",
  vessels: "Vessel tracking", alerts: "Alerts", history: "Historical data", settings: "Settings and data sources" };
