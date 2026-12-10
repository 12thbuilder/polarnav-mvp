import proj4 from "proj4";
import { register } from "ol/proj/proj4";
import { get as getProjection, toLonLat } from "ol/proj";

// NSIDC Sea Ice Polar Stereographic South (Hughes 1980 ellipsoid) — the native CRS of every NSIDC grid
// used here, so ice cells are displayed without resampling. The map view is extended north so the
// Cape Town departure is visible.
proj4.defs("EPSG:3412",
  "+proj=stere +lat_0=-90 +lat_ts=-70 +lon_0=0 +k=1 +x_0=0 +y_0=0 +a=6378273 +b=6356889.449 +units=m +no_defs");
register(proj4);
export const PROJ = getProjection("EPSG:3412")!;
PROJ.setExtent([-4_600_000, -4_600_000, 4_600_000, 7_200_000]);
PROJ.setWorldExtent([-180, -90, 180, -30]);   // needed by the graticule for a custom projection
export const HOME_CENTER = [600_000, 1_300_000];
export const HOME_RES = 9_000;

export function lonLat(xy: number[]): [number, number] {
  const [lon, lat] = toLonLat(xy, PROJ);
  return [lon, lat];
}
