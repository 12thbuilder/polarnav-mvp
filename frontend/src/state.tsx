import { createContext, useContext, useReducer } from "react";
import type { RoutePlan } from "./lib/api";

export type Section = "map" | "route" | "ice" | "vessels" | "alerts" | "history" | "settings";
export type Layers = { seaice: boolean; edge: boolean; icebergs: boolean; vessels: boolean; route: boolean;
  graticule: boolean; places: boolean };
export type Pick = "none" | "point" | "origin" | "destination" | "via" | "measure";

export type State = {
  section: Section; leftOpen: boolean; rightOpen: boolean; layers: Layers;
  temporal: "daily" | "monthly"; gridId: number | null; selected: number[] | null; pick: Pick;
  origin: number[] | null; destination: number[] | null; via: number[][]; originId: string; destId: string;
  ship: { ice_class: string; speed_kn: number; power_kw: number; ice_type: string };
  plan: RoutePlan | null; altKey: string | null; confirmedKey: string | null; measureNm: number | null;
  fitTo: number[] | null;
};

export const initial: State = {
  section: "map", leftOpen: true, rightOpen: true,
  layers: { seaice: true, edge: true, icebergs: false, vessels: false, route: true, graticule: true, places: true },
  temporal: "daily", gridId: null, selected: null, pick: "point",
  origin: null, destination: null, via: [], originId: "cape_town", destId: "bharati",
  ship: { ice_class: "PC5", speed_kn: 13, power_kw: 9000, ice_type: "medium_fy" },
  plan: null, altKey: null, confirmedKey: null, measureNm: null, fitTo: null,
};

type Action = { type: "set"; patch: Partial<State> } | { type: "layer"; key: keyof Layers; on: boolean };

function reducer(s: State, a: Action): State {
  if (a.type === "layer") return { ...s, layers: { ...s.layers, [a.key]: a.on } };
  return { ...s, ...a.patch };
}

const Ctx = createContext<{ s: State; set: (p: Partial<State>) => void; layer: (k: keyof Layers, on: boolean) => void } | null>(null);

export function StateProvider({ children }: { children: React.ReactNode }) {
  const [s, d] = useReducer(reducer, initial);
  return <Ctx.Provider value={{ s, set: (patch) => d({ type: "set", patch }), layer: (key, on) => d({ type: "layer", key, on }) }}>{children}</Ctx.Provider>;
}
export function useApp() {
  const c = useContext(Ctx);
  if (!c) throw new Error("StateProvider missing");
  return c;
}
