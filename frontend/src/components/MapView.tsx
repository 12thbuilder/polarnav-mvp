import { useEffect, useRef } from "react";
import OLMap from "ol/Map";
import View from "ol/View";
import Feature from "ol/Feature";
import { Point, LineString } from "ol/geom";
import type { Geometry } from "ol/geom";
import ImageLayer from "ol/layer/Image";
import VectorLayer from "ol/layer/Vector";
import Graticule from "ol/layer/Graticule";
import ImageStatic from "ol/source/ImageStatic";
import VectorSource from "ol/source/Vector";
import GeoJSON from "ol/format/GeoJSON";
import Draw from "ol/interaction/Draw";
import { ScaleLine, Zoom, Attribution } from "ol/control";
import { Circle, Fill, Stroke, Style, Text } from "ol/style";
import { getLength } from "ol/sphere";
import { useQuery } from "@tanstack/react-query";
import { api, type Grid, type Place } from "../lib/api";
import { HOME_CENTER, HOME_RES, PROJ, lonLat } from "../lib/proj";
import { useApp } from "../state";

const C = { land: "#263640", coast: "#4A5E6A", grat: "rgba(170,183,190,.18)", edge: "#D5E0E5", mist: "#AAB7BE",
  route: "#D5E0E5", alt: "#AAB7BE", caution: "#D6A64A" };
const reduced = () => window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;

function fade(layer: { setOpacity: (o: number) => void }, to = 1, ms = 250) {
  if (reduced()) return layer.setOpacity(to);
  const t0 = performance.now();
  const step = (t: number) => { const k = Math.min(1, (t - t0) / ms); layer.setOpacity(k * to); if (k < 1) requestAnimationFrame(step); };
  requestAnimationFrame(step);
}

export function MapView({ grid, places, onCursor }: { grid: Grid | null; places: Place[];
  onCursor: (ll: [number, number] | null) => void }) {
  const { s, set } = useApp();
  const el = useRef<HTMLDivElement>(null);
  const map = useRef<OLMap | null>(null);
  const L = useRef<Record<string, any>>({});
  const stateRef = useRef(s);
  stateRef.current = s;
  const land = useQuery({ queryKey: ["land"], queryFn: api.land, staleTime: Infinity });
  const edge = useQuery({ queryKey: ["edge", grid?.id], queryFn: () => api.edge(grid!.id), enabled: !!grid, staleTime: Infinity });

  // ---------------------------------------------------------------- init once
  useEffect(() => {
    const fmt = new GeoJSON();
    const landL = new VectorLayer({ source: new VectorSource(), zIndex: 2,
      style: new Style({ fill: new Fill({ color: C.land }), stroke: new Stroke({ color: C.coast, width: 0.8 }) }) });
    const iceL = new ImageLayer({ zIndex: 1, opacity: 1 });
    const edgeL = new VectorLayer({ source: new VectorSource(), zIndex: 3,
      style: new Style({ stroke: new Stroke({ color: C.edge, width: 1.2, lineDash: [4, 3] }) }) });
    const grat = new Graticule({ zIndex: 4, showLabels: true, wrapX: false, strokeStyle: new Stroke({ color: C.grat, width: 1 }),
      lonLabelStyle: new Text({ font: "10px IBM Plex Mono", fill: new Fill({ color: "rgba(170,183,190,.7)" }), textBaseline: "bottom" }),
      latLabelStyle: new Text({ font: "10px IBM Plex Mono", fill: new Fill({ color: "rgba(170,183,190,.7)" }), textAlign: "end" }),
      intervals: [30, 20, 10, 5], lonLabelPosition: 0.97, latLabelPosition: 0.99 });
    const routeSrc = new VectorSource();
    const routeL = new VectorLayer({ source: routeSrc, zIndex: 6, style: (f) => {
      const k = f.get("kind");
      if (k === "selected") return [new Style({ stroke: new Stroke({ color: "#101820", width: 5 }) }),
        new Style({ stroke: new Stroke({ color: C.route, width: 2.5 }) })];
      return new Style({ stroke: new Stroke({ color: C.alt, width: 1.3, lineDash: k === "shortest" ? [2, 4] : [7, 5] }) });
    } });
    const pinSrc = new VectorSource();
    const pinL = new VectorLayer({ source: pinSrc, zIndex: 8, declutter: true, style: (f) => {
      const k = f.get("kind");
      const r = k === "place" ? 4 : 5;
      return new Style({
        image: new Circle({ radius: r, fill: new Fill({ color: k === "selected" ? C.caution : "#101820" }),
          stroke: new Stroke({ color: k === "selected" ? "#101820" : C.mist, width: 1.5 }) }),
        text: f.get("label") ? new Text({ text: f.get("label"), font: "500 11px Inter", offsetX: 9, textAlign: "left",
          fill: new Fill({ color: "#D5E0E5" }), stroke: new Stroke({ color: "#101820", width: 3 }) }) : undefined });
    } });
    const measureSrc = new VectorSource();
    const measureL = new VectorLayer({ source: measureSrc, zIndex: 9,
      style: new Style({ stroke: new Stroke({ color: C.caution, width: 1.5, lineDash: [6, 4] }) }) });
    const m = new OLMap({
      target: el.current!, layers: [iceL, landL, edgeL, grat, routeL, pinL, measureL],
      controls: [new Zoom(), new ScaleLine({ units: "nautical" }), new Attribution({ collapsible: false })],
      view: new View({ projection: PROJ, center: HOME_CENTER, resolution: HOME_RES, minResolution: 600,
        maxResolution: 30_000, extent: PROJ.getExtent(), constrainOnlyCenter: true }),
    });
    m.on("pointermove", (e) => onCursor(lonLat(e.coordinate)));
    m.getViewport()?.addEventListener("mouseleave", () => onCursor(null));
    m.on("singleclick", (e) => {
      const st = stateRef.current;
      const p = e.coordinate.map(Math.round);
      if (st.pick === "measure") return;
      if (st.pick === "origin") set({ origin: p, originId: "custom", pick: "point" });
      else if (st.pick === "destination") set({ destination: p, destId: "custom", pick: "point" });
      else if (st.pick === "via") set({ via: [...st.via, p], pick: "point" });
      else set({ selected: p, rightOpen: true, section: st.section === "route" ? "route" : st.section === "map" || st.section === "history" ? st.section : "map" });
    });
    L.current = { m, fmt, landL, iceL, edgeL, grat, routeSrc, routeL, pinSrc, pinL, measureSrc, measureL };
    map.current = m;
    return () => m.setTarget(undefined);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // ---------------------------------------------------------------- data-driven layers
  useEffect(() => {
    if (!land.data) return;
    const { fmt, landL } = L.current;
    landL.getSource().clear();
    landL.getSource().addFeatures(fmt.readFeatures(land.data, { dataProjection: PROJ, featureProjection: PROJ }));
  }, [land.data]);

  useEffect(() => {
    const { iceL } = L.current;
    if (!iceL) return;
    if (!grid) { iceL.setSource(null); return; }
    iceL.setOpacity(0);
    iceL.setSource(new ImageStatic({ url: api.imageUrl(grid.id), imageExtent: grid.bbox, projection: PROJ, interpolate: false,
      attributions: `Sea ice: NSIDC ${grid.dataset_id} v${grid.version} (${grid.period_label})` }));
    fade(iceL, 1);
  }, [grid?.id]);

  useEffect(() => {
    const { edgeL, fmt } = L.current;
    if (!edgeL) return;
    edgeL.getSource().clear();
    if (edge.data) edgeL.getSource().addFeatures(fmt.readFeatures(edge.data, { dataProjection: PROJ, featureProjection: PROJ }));
  }, [edge.data]);

  useEffect(() => {
    const { iceL, edgeL, grat, routeL, pinL } = L.current;
    if (!iceL) return;
    iceL.setVisible(s.layers.seaice); edgeL.setVisible(s.layers.edge); grat.setVisible(s.layers.graticule);
    routeL.setVisible(s.layers.route); pinL.setVisible(s.layers.places);
  }, [s.layers]);

  // pins: places, chosen endpoints, via points, selection
  useEffect(() => {
    const { pinSrc } = L.current;
    if (!pinSrc) return;
    pinSrc.clear();
    const add = (xy: number[], kind: string, label?: string) => {
      const f = new Feature<Geometry>({ geometry: new Point(xy) }); f.set("kind", kind); if (label) f.set("label", label); pinSrc.addFeature(f);
    };
    places.forEach((p) => add(p.xy, "place", p.name));
    if (s.origin && s.originId === "custom") add(s.origin, "endpoint", "Origin");
    if (s.destination && s.destId === "custom") add(s.destination, "endpoint", "Destination");
    s.via.forEach((v, i) => add(v, "endpoint", `Via ${i + 1}`));
    if (s.selected) add(s.selected, "selected");
  }, [places, s.origin, s.destination, s.via, s.selected, s.originId, s.destId]);

  // routes: alternatives dashed, selected solid, drawn progressively
  useEffect(() => {
    const { routeSrc } = L.current;
    if (!routeSrc) return;
    routeSrc.clear();
    const alts = s.plan?.alternatives.filter((a) => a.feasible && a.geometry) ?? [];
    const sel = s.altKey ?? alts.find((a) => a.recommended)?.key;
    alts.filter((a) => a.key !== sel).forEach((a) => {
      const f = new Feature<Geometry>({ geometry: new LineString(a.geometry!.coordinates) }); f.set("kind", a.key); routeSrc.addFeature(f);
    });
    const a = alts.find((x) => x.key === sel);
    if (!a) return;
    const coords = a.geometry!.coordinates;
    const line = new LineString(reduced() ? coords : coords.slice(0, 2));
    const f = new Feature<Geometry>({ geometry: line }); f.set("kind", "selected"); routeSrc.addFeature(f);
    if (!reduced()) {
      const t0 = performance.now(), ms = 700;
      const step = (t: number) => { const k = Math.min(1, (t - t0) / ms); line.setCoordinates(coords.slice(0, Math.max(2, Math.ceil(k * coords.length)))); if (k < 1) requestAnimationFrame(step); };
      requestAnimationFrame(step);
    }
  }, [s.plan, s.altKey]);

  // fit requests (reset view, search, plan)
  useEffect(() => {
    const m = map.current;
    if (!m || !s.fitTo) return;
    const v = m.getView();
    if (s.fitTo.length === 2) v.animate({ center: s.fitTo, resolution: Math.min(v.getResolution()!, 3000), duration: reduced() ? 0 : 300 });
    else v.fit(s.fitTo, { padding: [60, 60, 60, 60], duration: reduced() ? 0 : 300 });
    set({ fitTo: null });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [s.fitTo]);

  // measurement tool (geodesic length on the ellipsoid via EPSG:4326)
  useEffect(() => {
    const { m, measureSrc } = L.current;
    if (!m) return;
    if (s.pick !== "measure") { measureSrc.clear(); return; }
    const draw = new Draw({ source: measureSrc, type: "LineString",
      style: new Style({ stroke: new Stroke({ color: C.caution, width: 1.5, lineDash: [6, 4] }),
        image: new Circle({ radius: 3, fill: new Fill({ color: C.caution }) }) }) });
    draw.on("drawstart", (e) => {
      measureSrc.clear();
      e.feature.getGeometry()!.on("change", (ev: any) => set({ measureNm: getLength(ev.target, { projection: PROJ }) / 1852 }));
    });
    m.addInteraction(draw);
    return () => { m.removeInteraction(draw); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [s.pick]);

  return <div ref={el} className="absolute inset-0 bg-sea" role="application" aria-label="Map of the Southern Ocean in NSIDC polar stereographic projection" />;
}
