const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

export function fmtCoord(lon: number, lat: number): string {
  const f = (v: number, p: string, n: string) => {
    const a = Math.abs(v), d = Math.floor(a), m = (a - d) * 60;
    return `${String(d).padStart(2, "0")}°${m.toFixed(1).padStart(4, "0")}′${v < 0 ? n : p}`;
  };
  return `${f(lat, "N", "S")} ${f(lon, "E", "W")}`;
}

/** Server timestamps are naive UTC ISO strings. Always rendered with the UTC suffix. */
export function fmtUtc(iso?: string | null, withTime = true): string {
  if (!iso) return "—";
  const d = new Date(iso.endsWith("Z") || iso.length <= 10 ? iso : iso + "Z");
  if (isNaN(+d)) return "—";
  const date = `${String(d.getUTCDate()).padStart(2, "0")} ${MONTHS[d.getUTCMonth()]} ${d.getUTCFullYear()}`;
  return withTime ? `${date} ${String(d.getUTCHours()).padStart(2, "0")}:${String(d.getUTCMinutes()).padStart(2, "0")} UTC` : date;
}

export function fmtMonth(isoDate: string): string {
  const [y, m] = isoDate.split("-").map(Number);
  return `${MONTHS[m - 1]} ${y}`;
}

export function fmtNum(v: number | null | undefined, digits = 0): string {
  return v == null || Number.isNaN(v) ? "—" : v.toLocaleString("en-GB", { minimumFractionDigits: digits, maximumFractionDigits: digits });
}

export function hoursToDh(h: number): string {
  const d = Math.floor(h / 24), r = Math.round(h - d * 24);
  return d ? `${d} d ${r} h` : `${r} h`;
}

export function ageLabel(iso: string | null | undefined, now = new Date()): string {
  if (!iso) return "never";
  const t = new Date(iso.endsWith("Z") ? iso : iso + "Z");
  const mins = Math.round((+now - +t) / 60000);
  if (mins < 1) return "just now";
  if (mins < 60) return `${mins} min ago`;
  if (mins < 48 * 60) return `${Math.round(mins / 60)} h ago`;
  return `${Math.round(mins / 1440)} d ago`;
}
