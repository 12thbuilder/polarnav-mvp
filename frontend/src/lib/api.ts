import { z } from "zod";

/* Every response is validated at the boundary. In "snapshot" builds (a single offline HTML file) the
   same endpoints are answered from an embedded copy of real API responses; the UI labels this. */

export const IS_SNAPSHOT = import.meta.env.MODE === "snapshot";
type Snap = { taken_at: string; responses: Record<string, unknown>; images: Record<string, string>;
              routes: Record<string, unknown> };
declare global { interface Window { __POLARNAV_SNAPSHOT__?: Snap } }
export const SNAPSHOT: Snap | undefined = typeof window !== "undefined" ? window.__POLARNAV_SNAPSHOT__ : undefined;

const ts = z.string().nullable();

export const Product = z.object({
  key: z.string(), dataset_id: z.string(), version: z.string(), title: z.string(), kind: z.string(),
  temporal: z.string(), observations: z.number(), first_obs: ts, latest_obs: ts,
  latest_published: ts.optional(), label: z.string(), last_checked: ts, last_check_status: z.string(),
  last_check_message: ts.optional(), last_successful_ingestion: ts, source_url: z.string().optional(),
  url_verified: z.boolean().optional(), notes: z.array(z.string()).optional(),
});
export const Status = z.object({
  generated_at: z.string(), today: z.string(),
  window: z.object({ start: z.string(), available_through: ts }),
  products: z.array(Product),
  icebergs: z.object({ label: z.string(), reason: z.string(), checked: z.array(z.string()) }),
  monthly_coverage: z.object({ months_in_window: z.number(), covered: z.number(), missing: z.array(z.string()) }),
  next_scheduled_check: ts, live_feeds: z.array(z.unknown()),
});
export type Status = z.infer<typeof Status>;

export const Grid = z.object({
  id: z.number(), product: z.string(), dataset_id: z.string(), version: z.string(), temporal: z.string(),
  obs_date: z.string(), period_label: z.string(), classification: z.literal("Observed"), preferred: z.boolean(),
  published_at: ts, retrieved_at: z.string(), processed_at: z.string(), extent_mkm2: z.number(),
  area_mkm2: z.number(), file: z.string(), origin: z.string(), crs: z.string(), bbox: z.array(z.number()).length(4),
});
export type Grid = z.infer<typeof Grid>;

export const ExtentPoint = z.object({ date: z.string(), extent_mkm2: z.number().nullable() });
export const Alert = z.object({ level: z.enum(["informational", "advisory", "caution", "warning", "critical"]),
  what: z.string(), where: z.string(), time: ts, detail: z.string().optional(), next_step: z.string() });
export type Alert = z.infer<typeof Alert>;
export const Place = z.object({ id: z.string(), name: z.string(), lon: z.number(), lat: z.number(), kind: z.string(),
  xy: z.array(z.number()) });
export type Place = z.infer<typeof Place>;
export const Run = z.object({ id: z.number(), product: z.string(), trigger: z.string(), started_at: z.string(),
  finished_at: ts, status: z.string(), files_listed: z.number(), files_new: z.number(), files_updated: z.number(),
  files_rejected: z.number(), latest_obs_date: ts, message: ts });
export const CellValue = z.object({ inside_grid: z.boolean(), lon: z.number().optional(), lat: z.number().optional(),
  concentration_pct: z.number().nullable().optional(), cell: z.string().optional() });

const Alt = z.object({ key: z.string(), label: z.string(), feasible: z.boolean(), reason: z.string().optional(),
  distance_nm: z.number().optional(), time_h: z.number().optional(), fuel_t: z.number().optional(),
  ice_nm: z.number().optional(), nogo_nm: z.number().optional(), max_conc_pct: z.number().optional(),
  hazards: z.array(z.object({ level: z.string(), text: z.string() })).optional(),
  geometry: z.object({ type: z.literal("LineString"), coordinates: z.array(z.array(z.number())) }).optional(),
  recommended: z.boolean(), why: z.array(z.string()).optional(),
  weather: z.record(z.string(), z.unknown()).optional() });
export const RoutePlan = z.object({ classification: z.string(), computed_at: z.string(),
  ice_data: z.object({ grid_id: z.number(), product: z.string(), dataset_id: z.string(), version: z.string(),
    observation_period: z.string(), published_at: ts, retrieved_at: z.string(), file: z.string() }),
  ship: z.record(z.string(), z.unknown()), endpoint_offsets_km: z.array(z.number()), alternatives: z.array(Alt),
  icebergs: z.object({ status: z.string(), detail: z.string() }), assumptions: z.array(z.string()) });
export type RoutePlan = z.infer<typeof RoutePlan>;
export type RouteAlt = z.infer<typeof Alt>;

export class ApiError extends Error {
  constructor(public status: number, public detail: unknown) { super(`API ${status}`); }
}

async function get<T>(path: string, schema: z.ZodType<T>): Promise<T> {
  if (IS_SNAPSHOT) {
    const r = SNAPSHOT?.responses[path];
    if (r === undefined) throw new ApiError(404, { detail: "Not included in this offline snapshot." });
    if (r && typeof r === "object" && "__error__" in (r as object)) {
      const e = (r as { __error__: { status: number; body: unknown } }).__error__;
      throw new ApiError(e.status, e.body);
    }
    return schema.parse(r);
  }
  const res = await fetch(path);
  const body = await res.json().catch(() => null);
  if (!res.ok) throw new ApiError(res.status, body);
  return schema.parse(body);
}

export const api = {
  status: () => get("/api/status", Status),
  grids: () => get("/api/seaice/grids", z.array(Grid)),
  extent: () => get("/api/seaice/extent", z.array(ExtentPoint)),
  alerts: () => get("/api/alerts", z.array(Alert)),
  places: () => get("/api/places", z.array(Place)),
  runs: () => get("/api/ingestion/runs", z.array(Run)),
  land: () => get("/api/basemap/land.geojson", z.record(z.string(), z.unknown())),
  edge: (id: number) => get(`/api/seaice/grids/${id}/edge.geojson`, z.record(z.string(), z.unknown())),
  value: (id: number, x: number, y: number) =>
    IS_SNAPSHOT ? Promise.reject(new ApiError(404, { detail: "Cell values need the live API." }))
      : get(`/api/seaice/grids/${id}/value?x=${x}&y=${y}`, CellValue),
  weather: (lat: number, lon: number) =>
    get(IS_SNAPSHOT ? "/api/weather/point" : `/api/weather/point?lat=${lat}&lon=${lon}`, z.record(z.string(), z.any())),
  imageUrl: (id: number) => (IS_SNAPSHOT ? SNAPSHOT?.images[String(id)] ?? "" : `/api/seaice/grids/${id}/image.png`),
  async plan(body: unknown, presetKey?: string): Promise<RoutePlan> {
    if (IS_SNAPSHOT) {
      const r = presetKey ? SNAPSHOT?.routes[presetKey] : undefined;
      if (!r) throw new ApiError(404, { detail: "This offline snapshot only contains the preset voyages." });
      return RoutePlan.parse(r);
    }
    const res = await fetch("/api/routes/plan", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body) });
    const j = await res.json().catch(() => null);
    if (!res.ok) throw new ApiError(res.status, j);
    return RoutePlan.parse(j);
  },
  async sync() {
    if (IS_SNAPSHOT) throw new ApiError(409, { detail: "Sync is not possible from an offline snapshot." });
    const res = await fetch("/api/ingestion/sync", { method: "POST" });
    if (!res.ok) throw new ApiError(res.status, await res.json().catch(() => null));
  },
};
